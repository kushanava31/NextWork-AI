"""Exercise the Phase 7 wire protocol against disposable career data."""

import asyncio
import json
import sys
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from nextmove_ai.discovery.models import Board
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.profile.models import (
    EvidenceReview,
    ProfileInfo,
    ProjectInput,
    ReviewDecision,
)
from nextmove_ai.profile.service import create_user, ingest_project, review_evidence
from nextmove_ai.storage.ingestion import ingest

pytest.importorskip("mcp")

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from nextmove_ai.mcp_server.server import main, open_read_database


def _database_url(database):
    with database.connect() as connection:
        search_path = connection.scalar(text("SHOW search_path"))
    return database.url.update_query_dict(
        {"options": f"-csearch_path={search_path.replace(' ', '')}"}
    ).render_as_string(hide_password=False)


async def _seed_listing(database):
    board = Board(
        key="mcp-synthetic",
        company="Synthetic MCP Employer",
        provider="greenhouse",
        slug="mcp-synthetic",
        board_url="https://job-boards.greenhouse.io/mcp-synthetic",
    )
    listing = {
        "id": 42,
        "title": "Software Engineer Intern",
        "absolute_url": "https://job-boards.greenhouse.io/mcp-synthetic/jobs/42",
        "location": {"name": "Pune"},
        "content": "<p>Requirements: Python and PostgreSQL.</p>",
    }
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"jobs": [listing]})
    )
    async with httpx.AsyncClient(transport=transport) as client:
        assert (await ingest(database, (board,), JsonHttpClient(client), "import"))[
            0
        ].status == "ok"


def test_stdio_discovery_calls_and_profile_isolation(database):
    user_id = create_user(
        database, ProfileInfo(location="Pune", email="private@example.com")
    )
    other_user = create_user(database, ProfileInfo(location="Chennai"))
    own = ingest_project(
        database,
        user_id,
        ProjectInput(
            title="Inventory service",
            description="I implemented the inventory service using Python and PostgreSQL.",
            contribution_attested=True,
        ),
    )
    other = ingest_project(
        database,
        other_user,
        ProjectInput(title="Other private project", description="Built with Java."),
    )
    assert own.project_id and other.project_id

    config = StdioServerParameters(
        command=sys.executable,
        args=["-c", "from nextmove_ai.mcp_server.server import main; main()"],
        env={
            "NEXTMOVE_DATABASE_URL": _database_url(database),
            "NEXTMOVE_MCP_USER_ID": str(user_id),
        },
    )

    async def verify():
        await _seed_listing(database)
        async with (
            stdio_client(config) as (read, write),
            ClientSession(read, write) as client,
        ):
            assert (await client.initialize()).serverInfo.name == "NextWork AI"
            tools = {item.name: item for item in (await client.list_tools()).tools}
            assert set(tools) == {
                "get_career_profile",
                "search_opportunities",
                "get_opportunity_details",
                "rank_opportunities",
                "check_opportunity_quality",
                "analyze_skill_gaps",
                "get_market_skill_demand",
                "recommend_projects",
                "get_project_evidence",
                "get_application_history",
                "prepare_application_draft",
                "prepare_interview",
            }
            for item in tools.values():
                assert item.outputSchema
                assert item.annotations.readOnlyHint
                assert "user_id" not in item.inputSchema.get("properties", {})

            resources = {
                str(item.uri) for item in (await client.list_resources()).resources
            }
            assert resources == {
                f"career://{item}"
                for item in (
                    "profile",
                    "skills",
                    "projects",
                    "preferences",
                    "learning-plan",
                )
            }
            plan = await client.read_resource("career://learning-plan")
            assert json.loads(plan.contents[0].text)["status"] == "target_role_required"
            assert {item.name for item in (await client.list_prompts()).prompts} == {
                "daily_career_briefing",
                "opportunity_analysis",
                "career_gap_review",
                "interview_preparation",
            }

            async def call(name, arguments=None):
                result = await client.call_tool(name, arguments)
                assert not result.isError, result.content
                return result.structuredContent

            profile = await call("get_career_profile")
            assert profile["information"]["location"] == "Pune"
            assert "private@example.com" not in json.dumps(profile)
            assert "Other private project" not in json.dumps(profile)
            spoof = await client.call_tool(
                "get_career_profile", {"user_id": str(other_user)}
            )
            assert spoof.isError or spoof.structuredContent == profile
            resource = await client.read_resource("career://profile")
            assert json.loads(resource.contents[0].text) == profile

            project = await call(
                "get_project_evidence", {"project_id": str(own.project_id)}
            )
            assert project["projects"][0]["title"] == "Inventory service"
            assert {item["key"] for item in project["skills"]} >= {
                "python",
                "postgresql",
            }
            assert "I implemented" not in json.dumps(project)
            inaccessible = await client.call_tool(
                "get_project_evidence", {"project_id": str(other.project_id)}
            )
            missing = await client.call_tool(
                "get_project_evidence", {"project_id": str(uuid4())}
            )
            assert inaccessible.isError and missing.isError
            assert inaccessible.content == missing.content

            results = await call(
                "search_opportunities", {"locations": ["pune"], "stage": "internship"}
            )
            listing = results["opportunities"][0]["id"]
            details = await call("get_opportunity_details", {"opportunity_id": listing})
            assert details["sources"][0]["external_id"] == "42"
            assert "raw_record" not in details["sources"][0]
            await call("check_opportunity_quality", {"opportunity_id": listing})
            draft = await call("prepare_application_draft", {"opportunity_id": listing})
            assert draft["review_required"] and draft["draft"] is None
            for evidence in own.evidence:
                review_evidence(
                    database,
                    user_id,
                    EvidenceReview(
                        evidence_id=evidence.id, decision=ReviewDecision.ACCEPTED
                    ),
                )
            approved_draft = await call(
                "prepare_application_draft", {"opportunity_id": listing}
            )
            assert "Python" in approved_draft["draft"]
            assert approved_draft["projects"][0]["title"] == "Inventory service"
            assert "private@example.com" not in json.dumps(draft)
            practice = await call("prepare_interview", {"opportunity_id": listing})
            assert set(practice["topics"]) >= {"Python", "PostgreSQL"}
            assert practice["practice_questions"]

            assert (await call("rank_opportunities"))["results"][0][
                "opportunity_id"
            ] == listing
            role = {"role": "Software Engineer"}
            assert (await call("get_market_skill_demand", role))["sample_size"] == 1
            assert (await call("analyze_skill_gaps", role))["market"][
                "sample_size"
            ] == 1
            assert (await call("recommend_projects", role))["projects"] == []
            assert await call("get_application_history") == {
                "status": "available",
                "entries": [],
            }
            prompt = await client.get_prompt(
                "opportunity_analysis", {"opportunity_id": listing}
            )
            assert listing in prompt.messages[0].content.text

            assert (
                await client.call_tool("search_opportunities", {"limit": 100})
            ).isError
            assert (
                await client.call_tool(
                    "get_opportunity_details", {"opportunity_id": "bad"}
                )
            ).isError

    asyncio.run(verify())


def test_postgres_enforces_mcp_read_only_transactions(database, monkeypatch):
    monkeypatch.setenv("NEXTMOVE_DATABASE_URL", _database_url(database))
    engine = open_read_database()
    try:
        with engine.begin() as connection:
            assert connection.scalar(text("SHOW transaction_read_only")) == "on"
            assert connection.scalar(text("SELECT count(*) FROM users")) == 0
            with pytest.raises(DBAPIError) as error:
                connection.execute(text("DELETE FROM users"))
            assert error.value.orig.sqlstate == "25006"
    finally:
        engine.dispose()


@pytest.mark.parametrize("value", ["", "not-a-uuid"])
def test_startup_rejects_untrusted_or_missing_identity(monkeypatch, value):
    monkeypatch.setenv("NEXTMOVE_MCP_USER_ID", value)
    with pytest.raises(
        SystemExit, match="Set NEXTMOVE_MCP_USER_ID to a saved profile UUID"
    ):
        main()


def test_agent_stdio_inherits_source_policy(database, monkeypatch):
    from nextmove_ai.agent.mcp import connect_tools

    owner = create_user(database)

    async def verify():
        monkeypatch.setenv("NEXTMOVE_SOURCE_POLICY_REQUIRED", "false")
        await _seed_listing(database)
        monkeypatch.setenv("NEXTMOVE_SOURCE_POLICY_REQUIRED", "true")
        async with connect_tools(owner, _database_url(database)) as client:
            result = await client.call("search_opportunities", {"locations": ["pune"]})
            assert result["opportunities"] == []

    asyncio.run(verify())


def test_saved_listing_cannot_replay_when_original_source_is_hidden(
    database, monkeypatch
):
    from nextmove_ai.agent.mcp import connect_tools
    from nextmove_ai.agent.runtime import Orchestrator
    from nextmove_ai.agent.state import RunStore

    owner = create_user(database)
    store = RunStore(database, owner)

    async def verify():
        monkeypatch.setenv("NEXTMOVE_SOURCE_POLICY_REQUIRED", "false")
        await _seed_listing(database)
        async with connect_tools(owner, _database_url(database)) as tools:
            result = await Orchestrator(
                reasoner=None, tools=tools, store=store, approve=lambda: True
            ).run("Find software internships in Pune")
        assert result.observations[0].evidence
        monkeypatch.setenv("NEXTMOVE_SOURCE_POLICY_REQUIRED", "true")
        view, trace = store.result(result.run_id)
        assert not view["observations"][0]["evidence"]
        assert not trace[0].evidence
        assert not store.context(result.run_id)["previous_opportunity_ids"]

    asyncio.run(verify())
