"""Private beta feedback and account data controls."""

import json
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.agent.schema import AgentRun, AgentToolExecution
from nextmove_ai.agent.state import visible_observations
from nextmove_ai.applications.schema import ApplicationEvent, ApplicationRow
from nextmove_ai.automation.schema import (
    Connection,
    MailSignal,
    Notification,
    Preferences,
    RecommendationSnapshot,
    WorkflowRun,
)
from nextmove_ai.profile.schema import (
    DocumentRow,
    EvidenceRow,
    PreferencesRow,
    ProfileRow,
    ProjectRow,
    UserRow,
    UserSkillRow,
)
from nextmove_ai.recommendations.schema import CareerFeedback
from nextmove_ai.source_intelligence.access import (
    policy_required,
    visible_briefing,
    visible_recommendations,
)
from nextmove_ai.storage.database import open_database

from .common import BETA_LIMITS, APIError, Database, Principal, counter_key, daily_quota
from .schema import (
    AccountDeletion,
    BetaEvent,
    BetaFeedback,
    BetaResearch,
    EmailChallenge,
    EmailIdentity,
    EmailInvite,
    RateCounter,
    WorkspaceItem,
)

router = APIRouter(tags=["Private beta"])
Rating = Annotated[int, Field(strict=True, ge=1, le=5)]


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trust_usefulness: Rating | None = None
    career_usefulness: Rating | None = None
    minutes_saved: Annotated[int, Field(strict=True, ge=0, le=1440)] | None = None
    relevance: Rating | None = None
    otherwise_missed: Annotated[int, Field(strict=True, ge=0, le=100)] | None = None
    recommendation_satisfaction: Rating | None = None
    preparation: Literal["completed", "blocked", "not_attempted"] | None = None
    interview: Literal["invited", "attended", "no_invitation"] | None = None
    continue_using: Literal["yes", "unsure", "no"] | None = None
    willingness_to_pay: Literal["yes", "unsure", "no"] | None = None

    @model_validator(mode="after")
    def meaningful(self):
        if all(value is None for value in self.model_dump().values()):
            raise ValueError("Provide at least one optional feedback answer.")
        return self


class Deletion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation: Literal["DELETE MY ACCOUNT"]


def _export(engine, owner):
    owned = (
        ProfileRow,
        PreferencesRow,
        ProjectRow,
        UserSkillRow,
        EvidenceRow,
        ApplicationRow,
        AgentRun,
        MailSignal,
        Notification,
        Preferences,
        RecommendationSnapshot,
        BetaFeedback,
        BetaEvent,
        BetaResearch,
        CareerFeedback,
        EmailIdentity,
        WorkspaceItem,
    )
    tables = {
        model.__tablename__: select(model.__table__).where(model.user_id == owner)
        for model in owned
    }
    tables.update(
        {
            "documents": select(
                *(col for col in DocumentRow.__table__.c if col.name != "original_pdf")
            ).where(DocumentRow.user_id == owner),
            "users": select(UserRow.__table__).where(UserRow.id == owner),
            "integration_connections": select(
                Connection.kind,
                Connection.status,
                Connection.settings,
                Connection.updated_at,
            ).where(Connection.user_id == owner),
            "workflow_runs": select(WorkflowRun.__table__).where(
                WorkflowRun.scope == str(owner)
            ),
            "application_events": select(ApplicationEvent.__table__)
            .join(ApplicationRow)
            .where(ApplicationRow.user_id == owner),
            "agent_tool_executions": select(AgentToolExecution.__table__)
            .join(AgentRun)
            .where(AgentRun.user_id == owner),
        }
    )
    with engine.connect().execution_options(
        isolation_level="REPEATABLE READ", postgresql_readonly=True
    ) as connection:
        yield '{"format":"nextmove.account/1"}\n'
        for name, statement in tables.items():
            for row in (
                connection.execution_options(yield_per=100)
                .execute(statement)
                .mappings()
            ):
                data = dict(row)
                if name == WorkspaceItem.__tablename__ and data["kind"] == "oauth":
                    continue
                if name == RecommendationSnapshot.__tablename__:
                    data["entries"] = visible_recommendations(
                        connection, data["entries"]
                    )
                elif (
                    policy_required()
                    and name == AgentRun.__tablename__
                    and data["result"]
                ):
                    data["result"]["observations"] = visible_observations(
                        connection, data["result"].get("observations", [])
                    )
                elif policy_required() and name == AgentToolExecution.__tablename__:
                    data["observation"] = visible_observations(
                        connection, [data["observation"]]
                    )[0]
                elif name == Notification.__tablename__ and data["kind"] == "briefing":
                    data["payload"] = visible_briefing(connection, data["payload"])
                yield (
                    json.dumps(
                        {"record": name, "data": jsonable_encoder(data)},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        yield '{"complete":true}\n'


@router.get(
    "/account/export",
    response_class=StreamingResponse,
    responses={200: {"content": {"application/x-ndjson": {}}}},
)
def export_account(engine: Database, account: Principal):
    daily_quota(engine, account.user_id, "exports")
    return StreamingResponse(
        _export(engine, account.user_id),
        media_type="application/x-ndjson",
        headers={
            "Content-Disposition": 'attachment; filename="nextmove-account.ndjson"'
        },
    )


def erase_account(session: Session, user: UserRow) -> None:
    owner = user.id
    for model in (
        EvidenceRow,
        UserSkillRow,
        DocumentRow,
        ProjectRow,
        PreferencesRow,
        ProfileRow,
    ):
        session.execute(delete(model).where(model.user_id == owner))
    session.execute(delete(WorkflowRun).where(WorkflowRun.scope == str(owner)))
    keys = [
        counter_key(f"user:{owner}"),
        counter_key(f"beta-report:{owner}"),
        *(counter_key(f"daily:{action}:{owner}") for action in BETA_LIMITS),
    ]
    session.execute(delete(RateCounter).where(RateCounter.key.in_(keys)))
    email = session.scalar(
        select(EmailIdentity.email).where(EmailIdentity.user_id == owner)
    )
    if email:
        session.execute(delete(EmailChallenge).where(EmailChallenge.email == email))
        session.execute(delete(EmailInvite).where(EmailInvite.email == email))
    session.delete(user)


@router.post("/account/deletion", status_code=204)
def delete_account(
    _confirmation: Deletion, engine: Database, account: Principal
) -> Response:
    owner = account.user_id
    with Session(engine) as session, session.begin():
        user = session.get(UserRow, owner, with_for_update=True)
        if not user:
            raise APIError(404, "account_missing", "The account is unavailable.")
        if session.scalar(
            select(Connection.kind)
            .where(Connection.user_id == owner, Connection.status == "active")
            .limit(1)
        ):
            raise APIError(
                409,
                "active_integrations",
                "Disconnect active integrations before deleting the account.",
            )
        running = session.scalar(
            select(AgentRun.id)
            .where(
                AgentRun.user_id == owner,
                AgentRun.status == "running",
                AgentRun.started_at > func.now() - timedelta(minutes=5),
            )
            .limit(1)
        )
        workflow = session.scalar(
            select(WorkflowRun.workflow)
            .where(
                WorkflowRun.scope == str(owner),
                WorkflowRun.status == "running",
                WorkflowRun.next_at > func.now(),
            )
            .limit(1)
        )
        if running or workflow:
            raise APIError(
                409,
                "account_busy",
                "Wait for active work to finish before deleting the account.",
            )
        erase_account(session, user)
        session.add(AccountDeletion(user_id=owner, deleted_at=datetime.now(UTC)))
    return Response(status_code=204)


@router.get("/beta/feedback", response_model=Feedback | None)
def feedback(engine: Database, account: Principal):
    with Session(engine) as session:
        row = session.get(BetaFeedback, account.user_id)
        return row.answers if row else None


@router.put("/beta/feedback", status_code=204)
def save_feedback(body: Feedback, engine: Database, account: Principal) -> Response:
    daily_quota(engine, account.user_id, "feedback")
    values = {
        "answers": body.model_dump(exclude_none=True),
        "updated_at": datetime.now(UTC),
    }
    with Session(engine) as session, session.begin():
        session.execute(
            insert(BetaFeedback)
            .values(user_id=account.user_id, **values)
            .on_conflict_do_update(
                index_elements=[BetaFeedback.user_id],
                set_=values,
            )
        )
    return Response(status_code=204)


def operator_summary(engine, *, participant_ids=None) -> dict:
    with Session(engine) as session:
        surveys = select(BetaFeedback.answers)
        if participant_ids is not None:
            surveys = surveys.where(BetaFeedback.user_id.in_(participant_ids))
        answers = session.scalars(surveys).all()
        active = session.scalar(select(func.count()).select_from(UserRow))

        def status_counts(model):
            return dict(
                session.execute(
                    select(model.status, func.count()).group_by(model.status)
                ).all()
            )

        summary = {
            "accounts": active,
            "agent_status": status_counts(AgentRun),
            "workflow_status": status_counts(WorkflowRun),
            "feedback_responses": len(answers),
        }
        # Suppress small cohorts and per-field answers with fewer than five replies.
        summary["feedback"] = {}
        for field in Feedback.model_fields:
            values = [answer[field] for answer in answers if field in answer]
            if len(values) >= 5:
                if isinstance(values[0], int):
                    summary["feedback"][field] = {
                        "responses": len(values),
                        "mean": round(sum(values) / len(values), 2),
                    }
                else:
                    summary["feedback"][field] = {
                        "responses": len(values),
                        "counts": dict(Counter(values)),
                    }
        return summary


if __name__ == "__main__":
    if sys.argv[1:] != ["summary"]:
        raise SystemExit("Usage: python -m nextmove_ai.api.beta summary")
    print(json.dumps(operator_summary(open_database()), indent=2))
