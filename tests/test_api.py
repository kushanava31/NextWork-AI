"""Real PostgreSQL integration coverage for the authenticated ASGI API."""

import json
import logging
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest

from nextmove_ai.profile.service import create_user

pytest.importorskip("fastapi")
pytest.importorskip("mcp")
pytest.importorskip("celery")

from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from tests.test_applications import posting  # noqa: F401
from tests.test_profile import _pdf

from nextmove_ai.agent.models import Usage
from nextmove_ai.api.app import create_app
from nextmove_ai.api.tokens import issue


@pytest.fixture
def clients(database):
    first, other = create_user(database), create_user(database)
    headers = [
        {"Authorization": f"Bearer {issue(database, user)}"} for user in (first, other)
    ]
    with TestClient(
        create_app(engine=database), raise_server_exceptions=False
    ) as client:
        yield client, first, headers


def test_authentication_profile_and_revocation(clients):
    client, user, (owner, other) = clients
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    denied = client.get("/v1/profile", headers={"X-User-ID": str(user)})
    assert denied.status_code == 401
    assert denied.json()["error"]["request_id"] == denied.headers["x-request-id"]
    assert client.get("/v1/auth/me", headers=owner).json()["user_id"] == str(user)
    assert (
        client.put("/v1/profile", headers=owner, json={"location": "Pune"}).status_code
        == 204
    )
    assert (
        client.get("/v1/profile", headers=other).json()["information"]["location"]
        is None
    )
    assert client.delete("/v1/auth/session", headers=owner).status_code == 204
    assert client.get("/v1/auth/me", headers=owner).status_code == 401


def test_upload_owner_pagination_and_invalid_document(clients):
    client, _, (owner, other) = clients
    documents = []
    for name in ("one", "two"):
        response = client.post(
            "/v1/documents",
            headers=owner,
            files={
                "file": (
                    f"{name}.pdf",
                    _pdf(f"Synthetic Candidate\n{name} Python"),
                    "application/pdf",
                )
            },
        )
        assert response.status_code == 201, response.text
        documents.append(response.json()["id"])
    result = client.get("/v1/documents?limit=1", headers=owner).json()
    assert result["next_offset"] == 1
    assert (
        client.get("/v1/documents?limit=1&offset=1", headers=owner).json()[
            "next_offset"
        ]
        is None
    )
    resource = f"/v1/documents/{documents[0]}"
    denied = client.get(resource, headers=other)
    assert denied.status_code == 404
    assert client.get(resource, headers=owner).json()["id"] == documents[0]
    bad = client.post(
        "/v1/documents",
        headers=owner,
        files={"file": ("bad.pdf", b"not a PDF", "application/pdf")},
    )
    assert bad.status_code == 422
    large = client.post(
        "/v1/documents",
        headers=owner,
        files={"file": ("large.pdf", b"x" * (9 * 1024**2), "application/pdf")},
    )
    assert large.status_code == 413


def test_filters_trust_and_private_applications(clients, posting):  # noqa: F811
    client, _, (owner, other) = clients
    identifier = posting["id"]
    response = client.get(
        "/v1/opportunities?q=python&location=bengaluru&stage=internship&limit=1",
        headers=owner,
    )
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["id"] == str(identifier)
    assert (
        client.get("/v1/opportunities?location=mumbai", headers=owner).json()["items"]
        == []
    )
    assert client.get("/v1/opportunities?limit=51", headers=owner).status_code == 422
    feedback = f"/v1/career/feedback/opportunity/{identifier}"
    assert (
        client.patch(
            feedback, headers=owner, json={"saved": True, "irrelevant": True}
        ).status_code
        == 204
    )
    assert client.get("/v1/career/saved", headers=owner).json()["items"] == [
        str(identifier)
    ]
    assert client.get("/v1/career/saved", headers=other).json()["items"] == []
    assert client.get("/v1/recommendations", headers=owner).json()["results"] == []
    explicit = client.get(
        f"/v1/recommendations?method=evidence&opportunity_id={identifier}",
        headers=owner,
    )
    assert explicit.json()["results"][0]["opportunity_id"] == str(identifier)

    assert (
        client.get(f"/v1/opportunities/{identifier}/trust", headers=owner).status_code
        == 200
    )
    assert (
        client.get(f"/v1/opportunities/{uuid4()}/trust", headers=owner).status_code
        == 404
    )
    assert (
        client.get("/v1/learning-plan?role=Python", headers=owner).json()["status"]
        == "ready"
    )
    result = client.post(
        "/v1/applications", headers=owner, data={"opportunity_id": str(identifier)}
    )
    assert result.status_code == 200, result.text
    application = result.json()
    path = f"/v1/approval-requests/{application['id']}"
    assert client.get(path, headers=other).status_code == 404
    reviewed = {"reviewed_digest": application["digest"]}
    assert (
        client.post(path + "/approve", headers=owner, json=reviewed).status_code == 409
    )
    assert client.get("/v1/applications", headers=other).json()["items"] == []
    reported = client.post(
        f"/v1/applications/{application['id']}/manual-submission",
        json=reviewed,
        headers=owner,
    )
    assert reported.json()["state"] == "reported"


def test_account_rate_limit_counts_across_sessions(database):
    user = create_user(database)
    first, second = (
        {"Authorization": f"Bearer {issue(database, user)}"} for _ in range(2)
    )
    with TestClient(create_app(engine=database, user_limit=1)) as client:
        assert client.get("/v1/auth/me", headers=first).status_code == 200
        response = client.get("/v1/auth/me", headers=second)
        assert response.status_code == 429 and response.headers["Retry-After"]


def test_agent_persisted_execution_stream_and_replay(database, caplog, monkeypatch):
    caplog.set_level(logging.INFO, logger="uvicorn.error.nextmove")
    monkeypatch.setenv("NEXTMOVE_AGENT_INPUT_USD_PER_MILLION", "2")
    monkeypatch.setenv("NEXTMOVE_AGENT_OUTPUT_USD_PER_MILLION", "8")
    monkeypatch.setenv("NEXTMOVE_BETA_DAILY_AGENT", "1")
    first, other = create_user(database), create_user(database)
    owner, foreign = (
        {"Authorization": f"Bearer {issue(database, user)}"} for user in (first, other)
    )

    class Reasoner:
        name = "test-reasoner"

        def __init__(self):
            self.index = 0

        async def decide(self, request):
            answers = [
                {
                    "objective": "opportunities",
                    "role": None,
                    "location": None,
                    "stage": None,
                    "check_quality": False,
                    "match_projects": False,
                    "analyze_gaps": False,
                },
                {
                    "action": "tool",
                    "tool": "search_opportunities",
                    "arguments_json": "{}",
                    "evidence_steps": [],
                },
                {
                    "action": "finish",
                    "tool": None,
                    "arguments_json": "{}",
                    "evidence_steps": [1],
                },
            ]
            answer = answers[self.index]
            self.index += 1
            return request.output_type.model_validate(answer), Usage(
                input_tokens=10, output_tokens=5
            )

    class Tools:
        names = frozenset({"search_opportunities"})
        default_role = None

        async def call(self, name, arguments):
            return {"opportunities": []}

    @asynccontextmanager
    async def backend(_engine, user_id, _model):
        assert user_id == first
        yield Reasoner(), Tools()

    with TestClient(
        create_app(engine=database, agent_backend=backend),
        raise_server_exceptions=False,
    ) as client:
        payload = {"goal": "Find internships", "approve_provider": True}
        denied = client.post(
            "/v1/agent/runs", headers=owner, json=payload | {"approve_provider": False}
        )
        assert denied.status_code == 422
        accepted = client.post("/v1/agent/runs", headers=owner, json=payload)
        assert accepted.status_code == 202, accepted.text
        body = accepted.json()
        path = body["events_url"]
        assert client.get(path, headers=foreign).status_code == 404
        result = client.get(path, headers=owner)
        assert (
            result.status_code == 200
            and "text/event-stream" in result.headers["content-type"]
        )
        assert "event: tool_started" in result.text
        assert "event: tool_finished" in result.text
        assert "event: run_finished" in result.text
        payloads = [
            json.loads(line[6:])
            for line in result.text.splitlines()
            if line.startswith("data: ")
        ]
        assert payloads[-1]["status"] == "completed"
        assert payloads[-1]["estimated_usd"] == "0.00018"
        replay = client.get(path, headers=owner | {"Last-Event-ID": "2"})
        assert (
            "event: tool_started" not in replay.text
            and "event: run_finished" in replay.text
        )
        assert client.get("/v1/agent/runs", headers=foreign).json()["items"] == []
        quota = client.post("/v1/agent/runs", headers=owner, json=payload)
        assert quota.status_code == 429
        assert quota.json()["error"]["code"] == "daily_quota_reached"
        assert (
            client.post(
                "/v1/agent/runs",
                headers=foreign,
                json=payload | {"previous_run_id": body["run_id"]},
            ).status_code
            == 404
        )
    events = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "uvicorn.error.nextmove"
    ]
    trace = [event for event in events if event["event"] == "agent_tool"]
    assert {event["status"] for event in trace} == {"running", "ok"}
    assert all(
        event["run_id"] == body["run_id"]
        and event["request_id"] == accepted.headers["x-request-id"]
        for event in trace
    )
    assert (
        payload["goal"] not in caplog.text and owner["Authorization"] not in caplog.text
    )


def test_stream_errors_emit_only_correlated_metadata(database, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error.nextmove")
    app = create_app(engine=database)

    @app.get("/test-stream")
    async def stream():
        async def chunks():
            yield "id: 1\ndata: {}\n\n"
            raise RuntimeError("synthetic-private-exception-message")

        return StreamingResponse(chunks(), media_type="text/event-stream")

    with TestClient(app) as client:
        response = client.get("/test-stream?synthetic-private-query-marker=1")
    assert response.text == "id: 1\ndata: {}\n\n"
    events = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "uvicorn.error.nextmove"
    ]
    assert {event["event"] for event in events} == {
        "request_failed",
        "request_completed",
    }
    assert all(
        event["request_id"] == response.headers["x-request-id"] for event in events
    )
    assert "synthetic-private" not in caplog.text


def test_search_binds_quoted_text_as_data(clients, posting):  # noqa: F811
    client, _, (owner, _) = clients
    response = client.get(
        "/v1/opportunities", headers=owner, params={"q": "engineer's résumé"}
    )
    assert response.status_code == 200
    assert response.json()["items"] == []
    assert (
        client.get(f"/v1/opportunities/{posting['id']}", headers=owner).status_code
        == 200
    )


def test_agent_run_cancel_and_delete_are_owner_scoped(clients, monkeypatch):
    import asyncio

    @asynccontextmanager
    async def blocked_backend(*_):
        await asyncio.sleep(30)
        yield None, None

    monkeypatch.setattr("nextmove_ai.api.agent.local_backend", blocked_backend)
    client, _, (owner, foreign) = clients
    response = client.post(
        "/v1/agent/runs",
        json={"goal": "Show my career profile", "mode": "local"},
        headers=owner,
    )
    assert response.status_code == 202
    run = f"/v1/agent/runs/{response.json()['run_id']}"
    assert client.post(f"{run}/cancel", headers=foreign).status_code == 404
    assert client.delete(run, headers=foreign).status_code == 404
    assert client.delete(run, headers=owner).status_code == 409
    assert client.post(f"{run}/cancel", headers=owner).status_code == 204
    assert client.get(run, headers=owner).json()["status"] == "cancelled"
    assert client.delete(run, headers=owner).status_code == 204
    assert client.get(run, headers=owner).status_code == 404
