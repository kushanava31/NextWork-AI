"""Owner-scoped PostgreSQL checkpoints for the agent."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from nextmove_ai.profile.schema import UserRow
from nextmove_ai.source_intelligence.access import policy_required, visible_source
from nextmove_ai.storage.schema import OpportunitySourceRow

from .models import Intent, Limits, ModelEvent, Observation, RunResult, Status, Usage
from .schema import AgentRun, AgentToolExecution


def visible_observations(executor, observations: list[dict]) -> list[dict]:
    """Recheck saved listing citations before replay or account export."""
    listing_tools = {
        "search_opportunities",
        "get_opportunity_details",
        "rank_opportunities",
        "check_opportunity_quality",
        "prepare_application_draft",
        "prepare_interview",
    }
    references = set()
    checked = set()
    for item in observations:
        if item["tool"] not in listing_tools or item["status"] != "ok":
            continue
        for evidence in item.get("evidence", []):
            if "id" in evidence and "source_url" in evidence:
                references.add((UUID(evidence["id"]), evidence["source_url"]))
        if identifier := item.get("model_data", {}).get("quality_checked_id"):
            checked.add(UUID(identifier))
    identifiers = {identifier for identifier, _ in references} | checked
    active = set()
    if identifiers:
        active = set(
            executor.execute(
                select(
                    OpportunitySourceRow.opportunity_id, OpportunitySourceRow.source_url
                ).where(
                    OpportunitySourceRow.opportunity_id.in_(identifiers),
                    OpportunitySourceRow.available.is_(True),
                    visible_source(),
                )
            )
        )
    visible_ids = {identifier for identifier, _ in active}
    sanitized = []
    for item in observations:
        if item["tool"] not in listing_tools or item["status"] != "ok":
            sanitized.append(item)
            continue
        citations = {
            (UUID(evidence["id"]), evidence["source_url"])
            for evidence in item.get("evidence", [])
            if "id" in evidence and "source_url" in evidence
        }
        identifier = item.get("model_data", {}).get("quality_checked_id")
        # Stored reports can quote fields whose rights change independently.
        stale = citations - active or (
            identifier and UUID(identifier) not in visible_ids
        )
        if stale:
            item = item | {
                "insight": {
                    "message": "The original source evidence must be checked again."
                },
                "model_data": {},
                "evidence": [],
            }
        elif item["tool"] == "get_opportunity_details" and policy_required():
            item = item | {
                "insight": {"status": item.get("insight", {}).get("status")},
                "evidence": [
                    {key: value for key, value in evidence.items() if key != "sources"}
                    for evidence in item.get("evidence", [])
                ],
            }
        sanitized.append(item)
    return sanitized


class HistoryUnavailable(LookupError):
    """A requested history record is absent or inaccessible."""


class RunInProgress(RuntimeError):
    """The owner already has an active turn."""


class RunStore:
    def __init__(self, engine: Engine, user_id: UUID) -> None:
        self._engine = engine
        self._user_id = user_id

    def context(self, previous: UUID | None) -> dict:
        if previous is None:
            return {}
        with Session(self._engine) as session:
            row = session.scalar(
                select(AgentRun).where(
                    AgentRun.id == previous,
                    AgentRun.user_id == self._user_id,
                    AgentRun.status.in_(
                        (
                            Status.COMPLETED,
                            Status.PARTIAL,
                            Status.CANCELLED,
                            Status.FAILED,
                        )
                    ),
                )
            )
            if row is None:
                raise HistoryUnavailable("Previous conversation turn is unavailable.")
            recorded = (row.result or {}).get("observations", [])
            if row.status in (Status.CANCELLED, Status.FAILED):
                recorded = list(
                    session.scalars(
                        select(AgentToolExecution.observation)
                        .where(AgentToolExecution.run_id == row.id)
                        .order_by(AgentToolExecution.step)
                    )
                )
            if policy_required():
                recorded = visible_observations(session, recorded)
            prior_ids = dict.fromkeys(
                record["id"]
                for item in recorded
                if item.get("status") == "ok"
                and item["tool"]
                in {
                    "search_opportunities",
                    "rank_opportunities",
                    "get_opportunity_details",
                }
                for record in item["evidence"]
            )
            if prior_ids:
                readable = set(
                    session.scalars(
                        select(OpportunitySourceRow.opportunity_id).where(
                            OpportunitySourceRow.opportunity_id.in_(
                                [UUID(identifier) for identifier in prior_ids]
                            ),
                            OpportunitySourceRow.available.is_(True),
                            visible_source(),
                        )
                    )
                )
                prior_ids = {
                    identifier: None
                    for identifier in prior_ids
                    if UUID(identifier) in readable
                }
            return {
                "previous_goal": row.goal,
                "previous_intent": row.intent,
                "previous_opportunity_ids": list(prior_ids)[:12],
            }

    def begin(
        self,
        goal: str,
        model: str,
        limits: Limits,
        previous: UUID | None,
        *,
        exclusive: bool = False,
    ) -> UUID:
        run_id = uuid4()
        with Session(self._engine) as session, session.begin():
            if exclusive:
                session.get_one(UserRow, self._user_id, with_for_update=True)
                active = session.scalar(
                    select(AgentRun.id)
                    .where(
                        AgentRun.user_id == self._user_id,
                        AgentRun.status == Status.RUNNING,
                        AgentRun.started_at >= datetime.now(UTC) - timedelta(minutes=5),
                    )
                    .limit(1)
                )
                if active is not None:
                    raise RunInProgress
            session.add(
                AgentRun(
                    id=run_id,
                    user_id=self._user_id,
                    previous_run_id=previous,
                    goal=goal,
                    model=model,
                    status=Status.RUNNING,
                    limits=limits.model_dump(),
                    usage=Usage().model_dump(),
                    model_calls=0,
                    started_at=datetime.now(UTC),
                )
            )
        return run_id

    def checkpoint(
        self,
        run_id: UUID,
        *,
        approved: bool,
        intent: Intent | None,
        usage: Usage,
        model_calls: int,
        model_events: list[ModelEvent],
    ) -> None:
        self._update(
            run_id,
            approved=approved,
            intent=intent.model_dump(mode="json") if intent else None,
            usage=usage.model_dump(),
            model_calls=model_calls,
            model_events=[event.model_dump(mode="json") for event in model_events],
        )

    def start_tool(
        self, run_id: UUID, observation: Observation, arguments: dict | None
    ) -> None:
        with Session(self._engine) as session, session.begin():
            session.add(
                AgentToolExecution(
                    run_id=run_id,
                    step=observation.step,
                    tool=observation.tool,
                    arguments=arguments,
                    observation=observation.model_dump(mode="json"),
                    started_at=datetime.now(UTC),
                )
            )

    def end_tool(self, run_id: UUID, observation: Observation) -> None:
        with Session(self._engine) as session, session.begin():
            row = session.get_one(AgentToolExecution, (run_id, observation.step))
            row.observation = observation.model_dump(mode="json")
            row.finished_at = datetime.now(UTC)

    def finish(self, result: RunResult) -> None:
        self._update(
            result.run_id,
            status=result.status,
            usage=result.usage.model_dump(),
            result=result.model_dump(mode="json"),
            finished_at=datetime.now(UTC),
        )

    def _update(self, run_id: UUID, **values) -> None:
        with Session(self._engine) as session, session.begin():
            session.execute(
                update(AgentRun)
                .where(AgentRun.id == run_id, AgentRun.user_id == self._user_id)
                .values(**values)
            )

    def result(self, run_id: UUID) -> tuple[dict, tuple[Observation, ...]]:
        with Session(self._engine) as session:
            row = session.scalar(
                select(AgentRun).where(
                    AgentRun.id == run_id, AgentRun.user_id == self._user_id
                )
            )
            if row is None:
                raise HistoryUnavailable("Agent run is unavailable.")
            observations = session.scalars(
                select(AgentToolExecution)
                .where(AgentToolExecution.run_id == run_id)
                .order_by(AgentToolExecution.step)
            )
            result = row.result or {
                "run_id": str(row.id),
                "status": row.status,
                "usage": row.usage,
            }
            trace = [item.observation for item in observations]
            if policy_required():
                trace = visible_observations(session, trace)
                if "observations" in result:
                    result = result | {
                        "observations": visible_observations(
                            session, result["observations"]
                        )
                    }
            return (
                result
                | {
                    "model": row.model,
                    "goal": row.goal,
                    "model_calls": row.model_calls,
                    "model_events": row.model_events,
                    "approved": row.approved,
                },
                tuple(Observation.model_validate(item) for item in trace),
            )

    def list_runs(self, *, limit: int, offset: int) -> list[dict]:
        with Session(self._engine) as session:
            return [
                dict(row)
                for row in session.execute(
                    select(
                        AgentRun.id.label("run_id"),
                        AgentRun.previous_run_id,
                        AgentRun.status,
                        AgentRun.started_at,
                        AgentRun.finished_at,
                    )
                    .where(AgentRun.user_id == self._user_id)
                    .order_by(AgentRun.started_at.desc(), AgentRun.id.desc())
                    .limit(limit)
                    .offset(offset)
                ).mappings()
            ]

    def require_reservation(
        self, run_id: UUID, goal: str, previous: UUID | None
    ) -> None:
        with Session(self._engine) as session:
            exists = session.scalar(
                select(AgentRun.id).where(
                    AgentRun.id == run_id,
                    AgentRun.user_id == self._user_id,
                    AgentRun.status == Status.RUNNING,
                    AgentRun.goal == goal,
                    AgentRun.previous_run_id == previous,
                )
            )
            if exists is None:
                raise HistoryUnavailable("Agent run is unavailable.")

    def delete(self, run_id: UUID) -> None:
        with Session(self._engine) as session, session.begin():
            row = session.scalar(
                select(AgentRun)
                .where(AgentRun.id == run_id, AgentRun.user_id == self._user_id)
                .with_for_update()
            )
            if row is None:
                raise HistoryUnavailable("Agent run is unavailable.")
            if row.status == Status.RUNNING and row.started_at >= datetime.now(
                UTC
            ) - timedelta(minutes=5):
                raise RunInProgress
            session.delete(row)
