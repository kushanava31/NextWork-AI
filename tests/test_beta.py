"""Private beta controls exercised through authenticated REST and PostgreSQL."""

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

pytest.importorskip("fastapi")
pytest.importorskip("celery")
pytest.importorskip("mcp")

from fastapi.testclient import TestClient
from tests.test_profile import _pdf

from nextmove_ai.agent.models import Limits
from nextmove_ai.agent.schema import AgentRun
from nextmove_ai.agent.state import RunStore
from nextmove_ai.api.app import create_app
from nextmove_ai.api.beta import operator_summary
from nextmove_ai.api.tokens import issue
from nextmove_ai.automation.schema import Connection, WorkflowRun
from nextmove_ai.profile.models import ProfileInfo
from nextmove_ai.profile.service import create_user


def test_feedback_export_deletion_and_owner_boundaries(database, monkeypatch):
    monkeypatch.setenv("NEXTMOVE_BETA_DAILY_EXPORTS", "1")
    owner = create_user(database, ProfileInfo(name="Beta Owner"))
    other = create_user(database, ProfileInfo(name="Unrelated Account"))
    bearer = issue(database, owner)
    headers = {"Authorization": f"Bearer {bearer}"}
    other_headers = {"Authorization": f"Bearer {issue(database, other)}"}
    now = datetime.now(UTC)
    with Session(database) as session, session.begin():
        session.add_all(
            [
                Connection(
                    user_id=owner,
                    kind="gmail",
                    subject="credential-subject",
                    client_id="test",
                    generation=uuid4(),
                    updated_at=now,
                    status="active",
                    credential=b"ciphertext-marker",
                    settings={},
                ),
                WorkflowRun(
                    workflow="briefing",
                    scope=str(owner),
                    slot="2026-12-09",
                    status="succeeded",
                    attempts=1,
                    lease=uuid4(),
                    next_at=now,
                    updated_at=now,
                ),
            ]
        )

    with TestClient(create_app(engine=database)) as client:
        assert (
            client.put("/v1/beta/feedback", json={"minutes_saved": 12}).status_code
            == 401
        )
        assert (
            client.put(
                "/v1/beta/feedback", headers=headers, json={"interview": "unknown"}
            ).status_code
            == 422
        )
        assert (
            client.put(
                "/v1/beta/feedback",
                headers=headers,
                json={"minutes_saved": 12, "relevance": 4},
            ).status_code
            == 204
        )
        assert client.get("/v1/beta/feedback", headers=headers).json() == {
            "minutes_saved": 12,
            "relevance": 4,
            "trust_usefulness": None,
            "career_usefulness": None,
            "otherwise_missed": None,
            "recommendation_satisfaction": None,
            "preparation": None,
            "interview": None,
            "continue_using": None,
            "willingness_to_pay": None,
        }
        assert client.get("/v1/beta/feedback", headers=other_headers).json() is None
        assert operator_summary(database)["feedback"] == {}
        assert (
            client.post(
                "/v1/documents",
                headers=headers,
                files={
                    "file": ("fixture.pdf", _pdf("Name: Beta Owner"), "application/pdf")
                },
            ).status_code
            == 201
        )
        export = client.get(
            "/v1/account/export", headers=headers, params={"user_id": other}
        )
        assert export.status_code == 200
        assert "attachment" in export.headers["content-disposition"]
        assert "Beta Owner" in export.text
        assert "Unrelated Account" not in export.text
        assert (
            bearer not in export.text
            and "ciphertext-marker" not in export.text
            and "credential-subject" not in export.text
        )
        rows = [json.loads(line) for line in export.text.splitlines()]
        assert rows[-1] == {"complete": True}
        assert {"documents", "beta_feedback", "workflow_runs"} <= {
            row.get("record") for row in rows
        }
        limited = client.get("/v1/account/export", headers=headers)
        assert (
            limited.status_code == 429
            and limited.json()["error"]["code"] == "daily_quota_reached"
        )
        assert int(limited.headers["retry-after"]) > 0
        assert (
            client.get("/v1/account/export", headers=other_headers).status_code == 200
        )

        path = "/v1/account/deletion"
        confirm = {"confirmation": "DELETE MY ACCOUNT"}
        assert (
            client.post(
                path, headers=headers, json={"confirmation": "delete"}
            ).status_code
            == 422
        )
        assert (
            client.post(
                path, headers=headers, json=confirm | {"user_id": str(other)}
            ).status_code
            == 422
        )
        assert (
            client.post(path, headers=headers, json=confirm).json()["error"]["code"]
            == "active_integrations"
        )
        with Session(database) as session, session.begin():
            session.get_one(Connection, (owner, "gmail")).status = "revoked"
        run = RunStore(database, owner).begin("fixture goal", "fixture", Limits(), None)
        assert (
            client.post(path, headers=headers, json=confirm).json()["error"]["code"]
            == "account_busy"
        )
        with Session(database) as session, session.begin():
            session.get_one(AgentRun, run).status = "failed"
        assert client.post(path, headers=headers, json=confirm).status_code == 204
        assert client.get("/v1/auth/me", headers=headers).status_code == 401
        assert client.get("/v1/auth/me", headers=other_headers).status_code == 200

    assert operator_summary(database)["feedback_responses"] == 0
    with Session(database) as session:
        assert session.get(WorkflowRun, ("briefing", str(owner), "2026-12-09")) is None
        assert session.get(AgentRun, run) is None
        assert session.get(Connection, (owner, "gmail")) is None


def test_pdf_quota_is_checked_before_extraction(database, monkeypatch):
    monkeypatch.setenv("NEXTMOVE_BETA_DAILY_UPLOADS", "1")
    headers = {"Authorization": f"Bearer {issue(database, create_user(database))}"}
    with TestClient(create_app(engine=database)) as client:
        files = {"file": ("fixture.pdf", _pdf("Name: Synthetic"), "application/pdf")}
        assert (
            client.post("/v1/documents", headers=headers, files=files).status_code
            == 201
        )
        assert (
            client.post("/v1/documents", headers=headers, files=files).status_code
            == 429
        )
