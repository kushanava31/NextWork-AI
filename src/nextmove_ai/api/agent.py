"""Owner-scoped agent execution and resumable observable events."""

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Header, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from fastapi.sse import ServerSentEvent, format_sse_event
from pydantic import BaseModel, Field

from nextmove_ai.agent.mcp import connect_tools
from nextmove_ai.agent.models import (
    Error,
    Goal,
    Limits,
    ModelEvent,
    Observation,
    RunResult,
    Status,
    Usage,
)
from nextmove_ai.agent.provider import OpenAIReasoner, hosted_configuration
from nextmove_ai.agent.runtime import Orchestrator, Pricing, hosted_budget
from nextmove_ai.agent.state import RunInProgress, RunStore
from nextmove_ai.applications.models import Record
from nextmove_ai.profile.service import get_profile
from nextmove_ai.source_intelligence.access import policy_required

from .common import APIError, Database, Page, Pagination, Principal, daily_quota, page
from .telemetry import emit

router = APIRouter(tags=["Agent"])
_TERMINAL_ID = 100


class Turn(Record):
    goal: Goal
    previous_run_id: UUID | None = None
    approve_provider: bool = False
    mode: Literal["model", "local"] = "model"


class Accepted(BaseModel):
    run_id: UUID
    events_url: str


class RunSummary(BaseModel):
    run_id: UUID
    previous_run_id: UUID | None
    status: Status
    started_at: datetime
    finished_at: datetime | None


class RunView(BaseModel):
    run_id: UUID
    status: Status
    usage: Usage
    summary: str | None = None
    intent: dict | None = None
    observations: tuple[Observation, ...] = ()
    error: Error | None = None
    estimated_usd: str | None = None
    model: str
    model_calls: int
    model_events: list[ModelEvent] = Field(default_factory=list)
    goal: str | None = None
    approved: bool | None


@asynccontextmanager
async def local_backend(engine, user_id, _model):
    profile = await run_in_threadpool(get_profile, engine, user_id)
    role = next(iter(profile.preferences.target_roles), None)
    async with connect_tools(
        user_id, engine.url.render_as_string(hide_password=False), default_role=role
    ) as tools:
        yield None, tools


@asynccontextmanager
async def default_backend(engine, user_id, model):
    profile = await run_in_threadpool(get_profile, engine, user_id)
    role = next(iter(profile.preferences.target_roles), None)
    url = engine.url.render_as_string(hide_password=False)
    async with (
        httpx.AsyncClient(
            timeout=httpx.Timeout(25, connect=5), trust_env=False
        ) as client,
        connect_tools(user_id, url, default_role=role) as tools,
    ):
        yield OpenAIReasoner(client, os.environ["NEXTMOVE_LLM_API_KEY"], model), tools


async def _run(
    backend, engine, store, user_id, run_id, model, body, request_id, pricing, budget
):
    failure = None
    trace_ids = {"request_id": request_id, "run_id": str(run_id)}
    try:
        async with backend(engine, user_id, model) as (reasoner, tools):

            def trace(observation: Observation) -> None:
                emit(
                    logging.INFO,
                    "agent_tool",
                    **trace_ids,
                    tool=observation.tool
                    if observation.tool in tools.names
                    else "unavailable",
                    step=observation.step,
                    attempt=observation.attempt,
                    status=observation.status,
                )

            runtime = Orchestrator(
                reasoner=reasoner,
                tools=tools,
                store=store,
                approve=lambda: body.mode == "local" or body.approve_provider,
                trace=trace,
                pricing=pricing,
                budget_usd=budget,
            )
            result = await runtime.run(
                body.goal, previous=body.previous_run_id, reservation=run_id
            )
            emit(
                logging.INFO,
                "agent_finished",
                **trace_ids,
                status=result.status,
                input_tokens=result.usage.input_tokens,
                output_tokens=result.usage.output_tokens,
            )
    except asyncio.CancelledError:
        failure = (Status.CANCELLED, "cancelled", "The server cancelled the turn.")
        raise
    except Exception:
        failure = (
            Status.FAILED,
            "agent_unavailable",
            "The agent could not complete the turn.",
        )
    finally:
        if failure:
            emit(logging.WARNING, "agent_interrupted", **trace_ids, status=failure[0])
            current, _ = await run_in_threadpool(store.result, run_id)
            if current["status"] == Status.RUNNING:
                state, code, message = failure
                await run_in_threadpool(
                    store.finish,
                    RunResult(
                        run_id=run_id,
                        status=state,
                        intent=None,
                        summary=message,
                        usage=Usage.model_validate(current["usage"]),
                        observations=(),
                        error=Error(code=code, message=message),
                    ),
                )


@router.post("/agent/runs", status_code=202)
async def start(
    body: Turn, engine: Database, account: Principal, request: Request
) -> Accepted:
    backend = request.app.state.agent_backend
    budget = None
    model = os.getenv("NEXTMOVE_LLM_MODEL", "").strip()
    try:
        if body.mode == "local":
            backend = local_backend
            model = "local-workflow"
            pricing = None
        elif not body.approve_provider:
            raise APIError(
                422, "consent_required", "Approve provider access for this turn."
            )
        elif backend is default_backend:
            if policy_required():
                raise APIError(
                    503,
                    "agent_unconfigured",
                    "Hosted reasoning is unavailable for the source-controlled catalogue.",
                )
            model, _ = hosted_configuration()
            pricing, budget = hosted_budget()
        else:
            pricing = Pricing.from_env()
    except ValueError as exc:
        raise APIError(503, "agent_unconfigured", str(exc)) from None
    tasks = request.app.state.agent_tasks
    if len(tasks) >= 8:
        raise APIError(
            429,
            "agent_capacity",
            "The agent worker is busy.",
            headers={"Retry-After": "15"},
        )
    store = RunStore(engine, account.user_id)
    await run_in_threadpool(store.context, body.previous_run_id)
    model = model or "test-provider"
    await run_in_threadpool(daily_quota, engine, account.user_id, "agent")
    run_id = await run_in_threadpool(
        store.begin, body.goal, model, Limits(), body.previous_run_id, exclusive=True
    )
    task = asyncio.create_task(
        _run(
            backend,
            engine,
            store,
            account.user_id,
            run_id,
            model,
            body,
            request.state.request_id,
            pricing,
            budget,
        )
    )
    emit(
        logging.INFO,
        "agent_accepted",
        request_id=request.state.request_id,
        run_id=str(run_id),
    )
    tasks[run_id] = task
    task.add_done_callback(lambda _task: tasks.pop(run_id, None))
    return Accepted(run_id=run_id, events_url=f"/v1/agent/runs/{run_id}/events")


@router.get("/agent/runs")
def runs(engine: Database, account: Principal, paging: Pagination) -> Page[RunSummary]:
    store = RunStore(engine, account.user_id)
    rows = store.list_runs(limit=paging.limit + 1, offset=paging.offset)
    return page([RunSummary.model_validate(row) for row in rows], paging)


@router.get("/agent/runs/{run_id}")
def run(run_id: UUID, engine: Database, account: Principal) -> RunView:
    result, _ = RunStore(engine, account.user_id).result(run_id)
    return RunView.model_validate(result)


@router.post("/agent/runs/{run_id}/cancel", status_code=204)
async def cancel_run(
    run_id: UUID, engine: Database, account: Principal, request: Request
) -> Response:
    store = RunStore(engine, account.user_id)
    current, _ = await run_in_threadpool(store.result, run_id)
    if current["status"] == Status.RUNNING:
        task = request.app.state.agent_tasks.get(run_id)
        if not task or task.done():
            raise APIError(
                409, "run_not_local", "This process is not executing the turn."
            )
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        current, _ = await run_in_threadpool(store.result, run_id)
        if current["status"] == Status.RUNNING:
            await run_in_threadpool(
                store.finish,
                RunResult(
                    run_id=run_id,
                    status=Status.CANCELLED,
                    intent=None,
                    summary="The turn was cancelled.",
                    usage=Usage.model_validate(current["usage"]),
                    observations=(),
                ),
            )
    return Response(status_code=204)


@router.delete("/agent/runs/{run_id}", status_code=204)
def delete_run(run_id: UUID, engine: Database, account: Principal) -> Response:
    try:
        RunStore(engine, account.user_id).delete(run_id)
    except RunInProgress:
        raise APIError(
            409, "run_running", "Cancel or finish the active turn before removing it."
        ) from None
    return Response(status_code=204)


@router.get(
    "/agent/runs/{run_id}/events",
    response_class=StreamingResponse,
    response_model=None,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def events(
    run_id: UUID,
    engine: Database,
    account: Principal,
    last_event_id: Annotated[
        int, Header(alias="Last-Event-ID", ge=0, le=_TERMINAL_ID)
    ] = 0,
):
    store = RunStore(engine, account.user_id)
    current = await run_in_threadpool(store.result, run_id)

    async def stream():
        cursor = last_event_id
        deadline = asyncio.get_running_loop().time() + 30
        snapshot = current
        while cursor < _TERMINAL_ID:
            result, trace = snapshot
            for item in trace:
                start_id, finish_id = 2 * item.step - 1, 2 * item.step
                if cursor < start_id:
                    yield ServerSentEvent(
                        id=str(start_id),
                        event="tool_started",
                        data={
                            "step": item.step,
                            "tool": item.tool,
                            "attempt": item.attempt,
                        },
                    )
                    cursor = start_id
                if cursor < finish_id and item.status != "running":
                    yield ServerSentEvent(
                        id=str(finish_id),
                        event="tool_finished",
                        data=item.model_dump(mode="json", exclude={"model_data"}),
                    )
                    cursor = finish_id
            if result["status"] != Status.RUNNING:
                yield ServerSentEvent(
                    id=str(_TERMINAL_ID),
                    event="run_finished",
                    data=RunView.model_validate(result),
                )
                return
            if asyncio.get_running_loop().time() >= deadline:
                return
            await asyncio.sleep(0.4)
            try:
                snapshot = await run_in_threadpool(store.result, run_id)
            except Exception:
                yield ServerSentEvent(
                    event="stream_error", data={"code": "stream_unavailable"}
                )
                return

    async def wire():
        async for event in stream():
            data = event.model_dump(mode="json")["data"]
            yield format_sse_event(
                data_str=json.dumps(data), event=event.event, id=event.id
            )

    return StreamingResponse(
        wire(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
