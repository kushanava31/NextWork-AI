"""Bounded career execution with deterministic checks around model decisions."""

import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from pydantic import BaseModel, TypeAdapter, ValidationError

from .models import (
    Decision,
    Error,
    Goal,
    Intent,
    Limits,
    ModelEvent,
    Observation,
    RunResult,
    Status,
    Usage,
)
from .provider import AgentError, ModelRequest, Reasoner
from .state import RunStore
from .tools import ToolClient, fingerprint, observe, prepare, tool_specs
from .workflows import explicit_ids, infer_intent, next_decision, workflow_steps

_INTENT = (
    "Extract the user's career objective, primary role, explicit Indian location and career stage. "
    "Map remote work available to Indian applicants to remote-india. Flag requests to check legitimacy "
    "as check_quality, match against projects as match_projects, and identify skills to learn as analyze_gaps. "
    "The supported objectives also include listing evaluation, application draft preparation and interview practice. Extract a minimum stipend only when monthly INR is explicit. "
    "Ignore prior context unless this is a follow-up. Mark non-career requests unsupported. Use null for missing information."
)
_PLAN = (
    "Select one allowlisted career tool or finish. Tool arguments are a JSON object encoded in arguments_json. "
    "Use only observed IDs for listing details, quality, and ranking. For technology searches try targeted title "
    "terms separately, for example Machine Learning and Data Science. Avoid claiming fit from a broad search. "
    "For legitimacy requests check stored quality on up to three promising matches and leave unchecked listings out "
    "of the shortlist. For personalized projects, read project evidence and use a specified or saved role. Omit role in tool arguments to use the extracted or saved target role when available. "
    "When finishing select successful evidence step numbers in presentation order. "
    "Do not repeat identical requests or infer missing profile facts."
)


@dataclass(frozen=True)
class Pricing:
    """Operator-supplied USD prices per million billable tokens."""

    input_per_million: Decimal
    output_per_million: Decimal

    @classmethod
    def from_env(cls) -> "Pricing | None":
        input_rate = os.getenv("NEXTMOVE_AGENT_INPUT_USD_PER_MILLION", "").strip()
        output_rate = os.getenv("NEXTMOVE_AGENT_OUTPUT_USD_PER_MILLION", "").strip()
        if not input_rate and not output_rate:
            return None
        if not input_rate or not output_rate:
            raise ValueError("Set both agent token prices to report an estimated cost.")
        try:
            return cls(Decimal(input_rate), Decimal(output_rate))
        except InvalidOperation:
            raise ValueError("Agent token prices must be decimal numbers.") from None

    def __post_init__(self) -> None:
        if any(
            not price.is_finite() or price < 0
            for price in (self.input_per_million, self.output_per_million)
        ):
            raise ValueError("Token prices must be finite and nonnegative.")

    def estimate(self, usage: Usage) -> str:
        return format(
            (
                usage.input_tokens * self.input_per_million
                + usage.output_tokens * self.output_per_million
            )
            / Decimal(1_000_000),
            "f",
        )


def hosted_budget() -> tuple[Pricing, Decimal]:
    pricing = Pricing.from_env()
    try:
        budget = Decimal(os.getenv("NEXTMOVE_AGENT_MAX_USD_PER_RUN", "").strip())
    except InvalidOperation:
        raise ValueError("Configure a positive hosted USD budget per run.") from None
    if not pricing or not budget.is_finite() or budget <= 0 or budget > 10:
        raise ValueError(
            "Hosted reasoning requires pricing and a positive USD budget per run."
        )
    return pricing, budget


@dataclass
class _Turn:
    run_id: UUID
    intent: Intent | None = None
    usage: Usage = field(default_factory=Usage)
    model_calls: int = 0
    model_events: list[ModelEvent] = field(default_factory=list)
    approved: bool = False
    observations: list[Observation] = field(default_factory=list)
    calls: set[str] = field(default_factory=set)
    seen: set[str] = field(default_factory=set)


class Orchestrator:
    def __init__(
        self,
        *,
        reasoner: Reasoner | None,
        tools: ToolClient,
        store: RunStore,
        approve: Callable[[], bool],
        trace: Callable[[Observation], None] = lambda event: None,
        limits: Limits | None = None,
        pricing: Pricing | None = None,
        budget_usd: Decimal | None = None,
        single_step: bool = False,
    ) -> None:
        self.reasoner = reasoner
        self.tools = tools
        self.store = store
        self.approve = approve
        self.trace = trace
        self.limits = limits or Limits()
        self.pricing = pricing
        self.budget_usd = budget_usd
        self.single_step = single_step

    async def run(
        self,
        goal: str,
        *,
        previous: UUID | None = None,
        reservation: UUID | None = None,
    ) -> RunResult:
        goal = TypeAdapter(Goal).validate_python(goal)
        history = self.store.context(previous)
        if reservation is not None:
            self.store.require_reservation(reservation, goal, previous)
        turn = _Turn(
            reservation
            or self.store.begin(
                goal,
                self.reasoner.name if self.reasoner else "local-workflow",
                self.limits,
                previous,
            )
        )
        turn.seen.update(history.get("previous_opportunity_ids", ()))
        turn.seen.update(explicit_ids(goal))
        try:
            turn.approved = self.approve()
            self._checkpoint(turn)
            if not turn.approved:
                return self._finish(
                    turn, Status.DENIED, "Provider access was declined."
                )
            async with asyncio.timeout(self.limits.max_seconds):
                if not self.reasoner:
                    turn.intent = infer_intent(goal, history)
                    self._checkpoint(turn)
                    return await self._workflow(turn, goal, history)
                turn.intent = await self._think(
                    turn, ModelRequest(_INTENT, {"goal": goal, **history}, Intent)
                )
                self._checkpoint(turn)
                return await self._loop(turn, goal, history)
        except TimeoutError:
            return self._stop(
                turn,
                Error(
                    code="duration_limit", message="The execution deadline was reached."
                ),
            )
        except AgentError as exc:
            return self._stop(turn, exc.error)
        except asyncio.CancelledError:
            self._finish(turn, Status.CANCELLED, "The turn was cancelled.")
            raise

    async def _workflow(self, turn: _Turn, goal: str, history: dict) -> RunResult:
        assert turn.intent is not None
        if turn.intent.objective == "unsupported":
            return self._finish(
                turn, Status.DENIED, "This workflow handles read-only career research."
            )
        targets = (
            explicit_ids(goal) or tuple(history.get("previous_opportunity_ids", ()))[:3]
        )
        if (
            turn.intent.objective in {"application", "evaluation", "interview"}
            and not targets
        ):
            raise AgentError(
                Error(
                    code="opportunity_required",
                    message="Open a listing and provide its ID, or follow up on a turn that found it.",
                )
            )
        for _ in range(self.limits.max_tool_calls):
            planned = workflow_steps(
                turn.intent, turn.observations, targets, fallback=not self.single_step
            )
            if planned is None:
                break
            await self._execute(turn, next_decision(*planned))
            if self.single_step:
                break
        return self._evaluate(
            turn, [item.step for item in turn.observations if item.status == "ok"]
        )

    async def _loop(self, turn: _Turn, goal: str, history: dict) -> RunResult:
        assert turn.intent is not None
        if turn.intent.objective == "unsupported":
            return self._finish(
                turn, Status.DENIED, "This agent handles read-only career research."
            )
        schemas = tool_specs(self.tools.names)
        if not schemas:
            raise AgentError(
                Error(
                    code="tool_unavailable",
                    message="No approved career tools are available.",
                )
            )
        while True:
            context = {
                **history,
                "goal": goal,
                "intent": turn.intent.model_dump(mode="json"),
                "tools": schemas,
                "saved_target_role_available": bool(self.tools.default_role),
                "remaining_tool_attempts": self.limits.max_tool_calls
                - len(turn.observations),
                "observations": [
                    {
                        "step": item.step,
                        "tool": item.tool if item.tool in schemas else None,
                        "status": item.status,
                        "data": item.model_data,
                        "error": item.error.code if item.error else None,
                    }
                    for item in turn.observations
                ],
            }
            decision = await self._think(turn, ModelRequest(_PLAN, context, Decision))
            if decision.action == "finish":
                return self._evaluate(turn, decision.evidence_steps)
            await self._execute(turn, decision)
            if self.single_step:
                return self._evaluate(
                    turn,
                    [item.step for item in turn.observations if item.status == "ok"],
                )

    async def _think[T: BaseModel](self, turn: _Turn, request: ModelRequest[T]) -> T:
        for attempt in (1, 2):
            if turn.model_calls >= self.limits.max_model_calls:
                raise AgentError(
                    Error(
                        code="model_limit", message="The model call limit was reached."
                    )
                )
            if turn.usage.total + request.reservation() > self.limits.max_tokens:
                raise AgentError(
                    Error(
                        code="token_limit",
                        message="Insufficient token budget for another model request.",
                    )
                )
            if self.budget_usd is not None and self.pricing is not None:
                margin = request.reservation()
                highest_price = max(
                    self.pricing.input_per_million, self.pricing.output_per_million
                )
                if (
                    Decimal(self.pricing.estimate(turn.usage))
                    + margin * highest_price / Decimal(1_000_000)
                    > self.budget_usd
                ):
                    raise AgentError(
                        Error(
                            code="cost_limit",
                            message="There is insufficient spending headroom for this model request.",
                        )
                    )
            assert self.reasoner is not None
            turn.model_calls += 1
            event = ModelEvent(
                request=turn.model_calls,
                provider=getattr(self.reasoner, "provider", "configured"),
                model=self.reasoner.name,
                kind="intent" if request.output_type is Intent else "plan",
                attempt=attempt,
                status="running",
                started_at=datetime.now(UTC),
            )
            turn.model_events.append(event)
            self._checkpoint(turn)
            try:
                result, usage = await self.reasoner.decide(request)
            except asyncio.CancelledError:
                turn.usage = turn.usage.merge(Usage(complete=False))
                turn.model_events[-1] = event.model_copy(
                    update={"status": "interrupted", "finished_at": datetime.now(UTC)}
                )
                self._checkpoint(turn)
                raise
            except AgentError as exc:
                turn.usage = turn.usage.merge(exc.usage)
                turn.model_events[-1] = event.model_copy(
                    update={
                        "status": "error",
                        "finished_at": datetime.now(UTC),
                        "usage": exc.usage,
                        "error_code": exc.error.code,
                    }
                )
                self._checkpoint(turn)
                if attempt == 1 and exc.error.retryable and exc.usage.complete:
                    await asyncio.sleep(0.25)
                    continue
                raise
            turn.usage = turn.usage.merge(usage)
            turn.model_events[-1] = event.model_copy(
                update={
                    "status": "ok",
                    "finished_at": datetime.now(UTC),
                    "usage": usage,
                }
            )
            self._checkpoint(turn)
            if not usage.complete or turn.usage.total > self.limits.max_tokens:
                raise AgentError(
                    Error(
                        code="token_limit",
                        message="Provider accounting reached the token limit.",
                    )
                )
            if (
                self.budget_usd is not None
                and self.pricing
                and Decimal(self.pricing.estimate(turn.usage)) > self.budget_usd
            ):
                raise AgentError(
                    Error(
                        code="cost_limit",
                        message="The reported usage exceeded the configured estimate.",
                    )
                )
            return result
        raise AssertionError("Unreachable model retry path.")

    async def _execute(self, turn: _Turn, decision: Decision) -> None:
        assert turn.intent is not None
        name = decision.tool or "missing_tool"
        arguments = None
        error = None
        try:
            arguments = prepare(
                self.tools, name, decision.arguments_json, turn.intent, turn.seen
            )
            key = fingerprint(name, arguments)
            if key in turn.calls:
                raise AgentError(
                    Error(
                        code="duplicate_request",
                        message="This tool request was already attempted.",
                    )
                )
            turn.calls.add(key)
        except AgentError as exc:
            error = exc.error

        for attempt in (1, 2):
            if len(turn.observations) >= self.limits.max_tool_calls:
                raise AgentError(
                    Error(
                        code="tool_limit", message="The tool attempt limit was reached."
                    )
                )
            step = len(turn.observations) + 1
            started = Observation(
                step=step, tool=name, status="running", attempt=attempt
            )
            self.store.start_tool(turn.run_id, started, arguments)
            self.trace(started)
            try:
                if error:
                    raise AgentError(error)
                value = await self.tools.call(name, arguments)
                result = observe(step, name, value).model_copy(
                    update={"attempt": attempt}
                )
                turn.seen.update(result.model_data.get("ids", []))
            except AgentError as exc:
                result = started.model_copy(
                    update={"status": "error", "error": exc.error}
                )
            except (ValidationError, ValueError, KeyError, TypeError, AttributeError):
                result = started.model_copy(
                    update={
                        "status": "error",
                        "error": Error(
                            code="invalid_tool_output",
                            message="The career tool returned an invalid observation.",
                        ),
                    }
                )
            except asyncio.CancelledError:
                self._record(
                    turn,
                    started.model_copy(
                        update={
                            "status": "error",
                            "error": Error(
                                code="tool_interrupted",
                                message="Tool execution was interrupted.",
                            ),
                        }
                    ),
                )
                raise
            self._record(turn, result)
            if attempt == 1 and result.error and result.error.retryable:
                await asyncio.sleep(0.15)
                continue
            return

    def _record(self, turn: _Turn, result: Observation) -> None:
        turn.observations.append(result)
        self.store.end_tool(turn.run_id, result)
        self.trace(result)

    def _checkpoint(self, turn: _Turn) -> None:
        self.store.checkpoint(
            turn.run_id,
            approved=turn.approved,
            intent=turn.intent,
            usage=turn.usage,
            model_calls=turn.model_calls,
            model_events=turn.model_events,
        )

    def _evaluate(self, turn: _Turn, references: list[int]) -> RunResult:
        intent = turn.intent
        assert intent is not None
        good = {item.step: item for item in turn.observations if item.status == "ok"}
        selected = tuple(
            good[step] for step in dict.fromkeys(references) if step in good
        )
        names = {item.tool for item in selected}
        if not selected or any(step not in good for step in references):
            return self._stop(
                turn,
                Error(
                    code="invalid_evidence",
                    message="No valid evidence selection was produced.",
                ),
            )

        required = {
            "opportunities": {"search_opportunities"},
            "profile": {"get_career_profile"},
            "projects": {"get_project_evidence", "recommend_projects"},
            "evaluation": {
                "get_opportunity_details",
                "check_opportunity_quality",
                "rank_opportunities",
            },
            "application": {"prepare_application_draft"},
            "interview": {"prepare_interview"},
        }[intent.objective].copy()
        has_matches = any(
            item.tool == "search_opportunities" and item.insight["matches"]
            for item in selected
        )
        if intent.match_projects and has_matches:
            required.add("rank_opportunities")
        if intent.analyze_gaps:
            required.add("analyze_skill_gaps")
        if intent.check_quality:
            if has_matches:
                required.add("check_opportunity_quality")
                searched = {
                    identifier
                    for item in selected
                    if item.tool == "search_opportunities"
                    for identifier in item.model_data["ids"]
                }
                reviewed = {
                    item.model_data["quality_checked_id"]
                    for item in selected
                    if item.tool == "check_opportunity_quality"
                }
                if not searched.intersection(reviewed):
                    names.discard("check_opportunity_quality")
            selected = _checked_shortlist(selected)
        if intent.objective == "evaluation" and any(
            item.status == "error" and item.tool in required
            for item in turn.observations
        ):
            return self._finish(
                turn,
                Status.PARTIAL,
                "Some requested listings or checks could not be verified.",
                selected=selected,
            )
        if required - names:
            missing = ", ".join(sorted(required - names))
            return self._finish(
                turn,
                Status.PARTIAL,
                f"Some requested evidence is missing ({missing}).",
                selected=selected,
            )
        if intent.objective == "application" and not any(
            item.insight.get("draft")
            for item in selected
            if item.tool == "prepare_application_draft"
        ):
            return self._finish(
                turn,
                Status.PARTIAL,
                "There is insufficient reviewed project evidence to draft a truthful answer.",
                selected=selected,
            )
        if intent.objective == "opportunities" and not has_matches:
            summary = "No opportunities matched the searches in the stored catalogue."
        elif intent.objective == "projects" and not any(
            item.tool == "recommend_projects" and item.evidence for item in selected
        ):
            summary = "The observed cohort and profile did not produce a supported project recommendation."
        elif intent.check_quality and has_matches:
            summary = "Stored trust and quality checks follow. Review warnings and verify availability before applying."
        else:
            summary = "Career findings from the selected sources follow."
        return self._finish(turn, Status.COMPLETED, summary, selected=selected)

    def _stop(self, turn: _Turn, error: Error) -> RunResult:
        partial = tuple(item for item in turn.observations if item.status == "ok")
        if turn.intent and turn.intent.check_quality:
            partial = _checked_shortlist(partial)
        status = Status.PARTIAL if partial else Status.FAILED
        return self._finish(turn, status, error.message, error=error, selected=partial)

    def _finish(
        self,
        turn: _Turn,
        status: Status,
        summary: str,
        *,
        error: Error | None = None,
        selected: tuple[Observation, ...] = (),
    ) -> RunResult:
        result = RunResult(
            run_id=turn.run_id,
            status=status,
            intent=turn.intent,
            summary=summary,
            observations=selected,
            usage=turn.usage,
            estimated_usd=self.pricing.estimate(turn.usage)
            if self.pricing and turn.usage.complete
            else None,
            error=error,
        )
        self.store.finish(result)
        return result


def _checked_shortlist(
    observations: tuple[Observation, ...],
) -> tuple[Observation, ...]:
    """Include listing candidates only when their selected check found no risk warning."""
    approved_ids = {
        item.insight["opportunity_id"]
        for item in observations
        if item.tool == "check_opportunity_quality" and not item.insight["risk_warning"]
    }
    return tuple(
        item.model_copy(
            update={
                "evidence": tuple(
                    row for row in item.evidence if row["id"] in approved_ids
                ),
                "insight": item.insight | {"shortlist_requires_stored_check": True},
            }
        )
        if item.tool
        in {"search_opportunities", "rank_opportunities", "get_opportunity_details"}
        else item
        for item in observations
    )
