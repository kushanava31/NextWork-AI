"""Owner-scoped PostgreSQL checkpoints for the agent."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from nextmove_ai.profile.schema import UserRow

from .models import Intent, Limits, Observation, RunResult, Status, Usage
from .schema import AgentRun, AgentToolExecution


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
                    AgentRun.status.in_((Status.COMPLETED, Status.PARTIAL)),
                )
            )
            if row is None:
                raise HistoryUnavailable("Previous conversation turn is unavailable.")
            prior_ids = dict.fromkeys(
                record["id"]
                for item in (row.result or {}).get("observations", [])
                if item["tool"]
                in {
                    "search_opportunities",
                    "rank_opportunities",
                    "get_opportunity_details",
                }
                for record in item["evidence"]
            )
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
    ) -> None:
        self._update(
            run_id,
            approved=approved,
            intent=intent.model_dump(mode="json") if intent else None,
            usage=usage.model_dump(),
            model_calls=model_calls,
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
            return (
                (
                    row.result
                    or {"run_id": str(row.id), "status": row.status, "usage": row.usage}
                )
                | {
                    "model": row.model,
                    "model_calls": row.model_calls,
                    "approved": row.approved,
                },
                tuple(
                    Observation.model_validate(item.observation)
                    for item in observations
                ),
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
