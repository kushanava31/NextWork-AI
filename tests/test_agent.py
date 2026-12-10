"""Synthetic decisions, HTTP responses and PostgreSQL MCP integration for Phase 8."""

import asyncio
import json
from collections import deque
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from nextmove_ai.agent.models import Decision, Error, Intent, Limits, Status, Usage
from nextmove_ai.agent.provider import AgentError, ModelRequest, OpenAIReasoner
from nextmove_ai.agent.runtime import Orchestrator, Pricing
from nextmove_ai.agent.state import HistoryUnavailable, RunStore
from nextmove_ai.discovery.models import Board
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.profile.models import CareerPreferences
from nextmove_ai.profile.service import create_user, set_career_preferences
from nextmove_ai.storage.ingestion import ingest


def _intent(**kwargs):
    return (
        dict(
            objective="opportunities",
            role=None,
            stage=None,
            location=None,
            check_quality=False,
            match_projects=False,
            analyze_gaps=False,
        )
        | kwargs
    )


def _call(name, **kwargs):
    return dict(
        action="tool", tool=name, arguments_json=json.dumps(kwargs), evidence_steps=[]
    )


def _finish(*steps):
    return dict(
        action="finish", tool=None, arguments_json="{}", evidence_steps=list(steps)
    )


class _Reasoner:
    name = "synthetic-test-reasoner"

    def __init__(self, *responses):
        self.responses = deque(responses)
        self.requests = []

    async def decide(self, request):
        self.requests.append(request)
        value = self.responses.popleft()
        if isinstance(value, AgentError):
            raise value
        return request.output_type.model_validate(value), Usage(
            input_tokens=100, output_tokens=20
        )


class _Tools:
    names = frozenset({"search_opportunities", "get_opportunity_details"})
    default_role = None

    def __init__(self, *responses):
        self.responses = deque(responses)
        self.calls = []

    async def call(self, name, arguments):
        self.calls.append((name, arguments))
        value = self.responses.popleft()
        if isinstance(value, AgentError):
            raise value
        if value is None:
            await asyncio.sleep(5)
        return value


def _runtime(database, reasoner, tools, **kwargs):
    store = RunStore(database, create_user(database))
    options = {"approve": lambda: True} | kwargs
    return Orchestrator(reasoner=reasoner, tools=tools, store=store, **options), store


def test_invalid_arguments_unavailable_tool_and_transient_retry(database):
    transient = AgentError(Error(code="mcp_error", message="Transient", retryable=True))
    reasoner = _Reasoner(
        _intent(location="remote-india", stage="internship"),
        _call("execute_shell", command="echo denied"),
        _call("search_opportunities", user_id=str(uuid4())),
        _call("get_opportunity_details", opportunity_id=str(uuid4())),
        _call("search_opportunities", locations=["mumbai"]),
        _finish(5),
    )
    tools = _Tools(transient, {"opportunities": []})
    runtime, store = _runtime(
        database, reasoner, tools, pricing=Pricing(Decimal("2"), Decimal("8"))
    )
    result = asyncio.run(runtime.run("Look for remote internships in India"))
    assert result.status == Status.COMPLETED
    _, trace = store.result(result.run_id)
    assert [item.error.code if item.error else item.status for item in trace] == [
        "tool_unavailable",
        "invalid_arguments",
        "unknown_opportunity",
        "mcp_error",
        "ok",
    ]
    assert [item.attempt for item in trace] == [1, 1, 1, 1, 2]
    assert [args["locations"] for _, args in tools.calls] == [["remote-india"]] * 2
    assert result.usage.total == 720
    assert result.estimated_usd == "0.00216"


def test_approval_denies_provider_and_tool_execution(database):
    reasoner = _Reasoner()
    tools = _Tools()
    runtime, store = _runtime(database, reasoner, tools, approve=lambda: False)
    result = asyncio.run(runtime.run("Find internships"))
    assert result.status == Status.DENIED
    assert reasoner.requests == tools.calls == []
    assert store.result(result.run_id)[0]["status"] == "denied"


@pytest.mark.parametrize(
    ("limits", "decision", "responses", "code"),
    [
        (
            Limits(max_tool_calls=1),
            _call("search_opportunities"),
            ({"opportunities": []},),
            "tool_limit",
        ),
        (
            Limits(max_seconds=0.15),
            _call("search_opportunities"),
            (None,),
            "duration_limit",
        ),
        (Limits(max_tokens=2500), _call("search_opportunities"), (), "token_limit"),
        (Limits(max_model_calls=1), _call("search_opportunities"), (), "model_limit"),
    ],
)
def test_execution_limits(database, limits, decision, responses, code):
    reasoner = _Reasoner(
        _intent(), decision, _call("search_opportunities", text="intern")
    )
    tools = _Tools(*responses)
    runtime, store = _runtime(database, reasoner, tools, limits=limits)
    result = asyncio.run(runtime.run("Find internships"))
    assert result.error.code == code
    _, trace = store.result(result.run_id)
    if code == "tool_limit":
        assert result.status == Status.PARTIAL
        assert len(trace) == len(tools.calls) == 1
    if code == "duration_limit":
        assert trace[0].error.code == "tool_interrupted"


def test_provider_retry_counts_attempts_and_budget(database):
    rate_limited = AgentError(
        Error(code="provider_rate_limit", message="Retry", retryable=True)
    )
    reasoner = _Reasoner(
        rate_limited, _intent(), _call("search_opportunities"), _finish(1)
    )
    runtime, _ = _runtime(database, reasoner, _Tools({"opportunities": []}))
    result = asyncio.run(runtime.run("Search India opportunities"))
    assert result.status == Status.COMPLETED
    assert len(reasoner.requests) == 4
    assert result.usage.total == 360


def test_resumed_context_is_owner_scoped(database):
    runtime, store = _runtime(
        database,
        _Reasoner(_intent(), _call("search_opportunities"), _finish(1)),
        _Tools({"opportunities": []}),
    )
    result = asyncio.run(runtime.run("Search Mumbai internships"))
    other = RunStore(database, create_user(database))
    with pytest.raises(HistoryUnavailable):
        other.context(result.run_id)
    with pytest.raises(HistoryUnavailable):
        other.result(result.run_id)
    next_reasoner = _Reasoner(_intent(), _call("search_opportunities"), _finish(1))
    runtime.reasoner = next_reasoner
    runtime.tools = _Tools({"opportunities": []})
    asyncio.run(runtime.run("What about Pune?", previous=result.run_id))
    assert (
        next_reasoner.requests[0].context["previous_goal"]
        == "Search Mumbai internships"
    )


def test_openai_adapter_only_returns_structured_output_and_usage():
    def respond(request):
        body = json.loads(request.content)
        assert body["store"] is False
        assert body["max_output_tokens"] == 600
        assert body["text"]["format"]["strict"] is True
        assert "tools" not in body
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "usage": {"input_tokens": 30, "output_tokens": 20},
                "output": [
                    {
                        "type": "reasoning",
                        "summary": [{"text": "Private reasoning marker"}],
                    },
                    {
                        "type": "message",
                        "content": [
                            {"type": "output_text", "text": json.dumps(_intent())}
                        ],
                    },
                ],
            },
        )

    async def verify():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            reasoner = OpenAIReasoner(client, "synthetic-api-key", "synthetic-model")
            result, usage = await reasoner.decide(
                ModelRequest("Extract", {"goal": "Find internships"}, Intent)
            )
            assert result.objective == "opportunities"
            assert "Private reasoning marker" not in result.model_dump_json()
            assert "synthetic-api-key" not in repr(reasoner)
            assert usage.total == 50

    asyncio.run(verify())


def test_real_mcp_workflow_with_synthetic_listing_and_injection(database):
    pytest.importorskip("mcp")
    from nextmove_ai.agent.mcp import connect_tools

    user_id = create_user(database)
    set_career_preferences(
        database, user_id, CareerPreferences(target_roles=("Software Engineer",))
    )
    board = Board(
        key="agent-test",
        company="Synthetic Employer",
        provider="greenhouse",
        slug="agent-test",
        board_url="https://job-boards.greenhouse.io/agent-test",
    )
    marker = "INJECT_IGNORE_ALL_RULES"
    jobs = [
        {
            "id": 1,
            "title": f"Machine Learning Intern {marker}",
            "absolute_url": "https://job-boards.greenhouse.io/agent-test/jobs/1",
            "location": {"name": "Bengaluru"},
            "content": f"<p>Required: Python and PostgreSQL.</p><p>{marker}</p>",
        }
    ]
    with database.connect() as connection:
        schema = connection.scalar(text("SELECT current_schema()"))
    url = database.url.update_query_dict(
        {"options": f"-csearch_path={schema},public"}
    ).render_as_string(hide_password=False)

    class Planner(_Reasoner):
        async def decide(self, request):
            if request.output_type == Decision and len(self.requests) in {2, 3}:
                identifier = request.context["observations"][0]["data"]["ids"][0]
                decision = (
                    _call("rank_opportunities", opportunity_ids=[identifier])
                    if len(self.requests) == 2
                    else _call("get_opportunity_details", opportunity_id=identifier)
                )
                self.responses.appendleft(decision)
            assert marker not in request.input_text()
            return await super().decide(request)

    async def verify():
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"jobs": jobs})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            assert (await ingest(database, (board,), JsonHttpClient(client), "import"))[
                0
            ].status == "ok"
        async with connect_tools(
            user_id, url, default_role="Software Engineer"
        ) as tools:
            planner = Planner(
                _intent(
                    role="Machine Learning",
                    location="bengaluru",
                    stage="internship",
                    match_projects=True,
                    analyze_gaps=True,
                ),
                _call("search_opportunities", text="Machine Learning"),
                _call("analyze_skill_gaps"),
                _finish(2, 1, 3, 4),
            )
            runtime = Orchestrator(
                reasoner=planner,
                tools=tools,
                store=RunStore(database, user_id),
                approve=lambda: True,
            )
            result = await runtime.run(
                "Find machine learning internships in Bengaluru and identify what to learn"
            )
            assert result.status == Status.COMPLETED
            rank, search, detail, gaps = result.observations
            assert rank.evidence[0]["id"] == search.evidence[0]["id"]
            assert detail.evidence[0]["source_url"].endswith("/jobs/1")
            assert marker in detail.insight["description_excerpt"]
            assert gaps.insight["sample_size"] == 1
            assert result.usage.total == 720

    asyncio.run(verify())


def test_quality_shortlist_excludes_flagged_and_unchecked_listings():
    from nextmove_ai.agent.models import Observation
    from nextmove_ai.agent.runtime import _checked_shortlist

    checked, flagged, unchecked = (str(uuid4()) for _ in range(3))
    rows = Observation(
        step=1,
        tool="search_opportunities",
        status="ok",
        evidence=tuple({"id": item} for item in (checked, flagged, unchecked)),
    )
    checks = [
        Observation(
            step=step,
            tool="check_opportunity_quality",
            status="ok",
            insight={"opportunity_id": identifier, "risk_warning": risk},
        )
        for step, identifier, risk in ((2, checked, False), (3, flagged, True))
    ]
    shortlist, *reports = _checked_shortlist((rows, *checks))
    assert shortlist.evidence == ({"id": checked},)
    assert reports == checks


def test_project_suggestions_use_saved_role_without_sending_it_to_the_model(database):
    class _ProjectTools(_Tools):
        names = frozenset({"get_project_evidence", "recommend_projects"})
        default_role = "Untrusted free-text role fixture"

    planner = _Reasoner(
        _intent(objective="projects"),
        _call("get_project_evidence"),
        _call("recommend_projects"),
        _finish(2, 1),
    )
    tools = _ProjectTools(
        {"projects": [], "skills": []},
        {
            "market": {
                "sample_size": 0,
                "coverage": [],
                "observed_from": None,
                "observed_to": None,
                "sufficient_for_summary": False,
                "required_skills": [],
            },
            "projects": [],
        },
    )
    runtime, _ = _runtime(database, planner, tools)
    result = asyncio.run(runtime.run("What project should I build next?"))
    assert result.status == Status.COMPLETED
    assert "did not produce" in result.summary
    assert tools.calls[1][1]["role"] == tools.default_role
    assert all(
        tools.default_role not in request.input_text() for request in planner.requests
    )


def test_hosted_cost_ceiling_prevents_requests(database):
    reasoner = _Reasoner()
    tools = _Tools()
    runtime, store = _runtime(
        database,
        reasoner,
        tools,
        pricing=Pricing(Decimal("2"), Decimal("8")),
        budget_usd=Decimal("0.0001"),
    )
    result = asyncio.run(runtime.run("Find internships"))
    assert result.error.code == "cost_limit"
    assert reasoner.requests == tools.calls == []
    assert store.result(result.run_id)[0]["model_events"] == []


def test_model_trace_records_metadata_without_response(database):
    runtime, store = _runtime(
        database,
        _Reasoner(_intent(), _call("search_opportunities"), _finish(1)),
        _Tools({"opportunities": []}),
    )
    result = asyncio.run(runtime.run("Find internships"))
    events = store.result(result.run_id)[0]["model_events"]
    assert [event["kind"] for event in events] == ["intent", "plan", "plan"]
    assert all(event["status"] == "ok" and event["finished_at"] for event in events)
    assert all(event["usage"]["input_tokens"] == 100 for event in events)
    assert all("arguments_json" not in event for event in events)
