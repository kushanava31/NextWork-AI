"""Invite administration and consented, first-party beta research."""

import os
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.profile.schema import UserRow
from nextmove_ai.recommendations.models import Method
from nextmove_ai.recommendations.service import recommend
from nextmove_ai.source_intelligence.registry import coverage
from nextmove_ai.storage.database import open_database
from nextmove_ai.storage.queries import search

from .beta import operator_summary
from .common import APIError, Database, Principal, enforce_limit
from .email_auth import EmailRequest, beta_enrollment_open
from .schema import BetaEvent, BetaResearch, EmailIdentity, EmailInvite

router = APIRouter(prefix="/beta", tags=["Private beta research"])
Event = Literal[
    "onboarding_started",
    "onboarding_completed",
    "resume_uploaded",
    "profile_reviewed",
    "profile_ready",
    "opportunity_search",
    "recommendation_viewed",
    "opportunity_saved",
    "opportunity_dismissed",
    "source_opened",
    "draft_created",
    "application_reported",
    "gap_viewed",
    "project_saved",
    "agent_completed",
    "feedback_submitted",
    "return_visit",
]
Category = Literal[
    "bug",
    "feature",
    "recommendation",
    "extraction",
    "opportunity_data",
    "suspicious_listing",
    "security_privacy",
    "general",
]
Rating = Annotated[int, Field(strict=True, ge=1, le=5)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class InviteInput(Strict):
    email: str
    cohort: str = Field(pattern=r"^[a-z][a-z0-9-]{0,31}$")
    days: int = Field(default=7, ge=1, le=14)
    adult_confirmed: Literal[True]


class InviteView(Strict):
    id: UUID
    cohort: str
    status: Literal["registered", "invited", "expired"]
    expires_at: datetime


class Analytics(Strict):
    enabled: bool


class AnalyticsView(Analytics):
    participant: bool


class EventInput(Strict):
    event: Event


class Report(Strict):
    category: Category
    comment: str = Field(default="", max_length=800)
    diagnostic_id: UUID | None = None
    satisfaction: Rating | None = None


class Judgment(Strict):
    relevant: bool | None = None
    academic_eligibility: bool | None = None
    location_fit: bool | None = None
    role_fit: bool | None = None
    skills_fit: bool | None = None
    would_apply: bool | None = None
    seen_before: bool | None = None
    reason: (
        Literal[
            "eligibility",
            "location",
            "role",
            "skills",
            "stale",
            "already_seen",
            "other",
        ]
        | None
    ) = None


def beta_operator_id(owner: UUID) -> bool:
    return str(owner) in {
        value.strip()
        for value in os.getenv("NEXTMOVE_BETA_OPERATOR_IDS", "").split(",")
    }


def beta_operator(account: Principal) -> UUID:
    if not beta_operator_id(account.user_id):
        raise APIError(
            403,
            "operator_required",
            "Beta administration requires an operator account.",
        )
    return account.user_id


Operator = Annotated[UUID, Depends(beta_operator)]


def invite_view(row: EmailInvite, now: datetime) -> InviteView:
    return InviteView(
        id=row.id,
        cohort=row.cohort,
        expires_at=row.expires_at,
        status="registered"
        if row.redeemed_at
        else "expired"
        if row.expires_at <= now
        else "invited",
    )


@router.post("/admin/invites", status_code=201)
def invite(body: InviteInput, engine: Database, _operator: Operator) -> InviteView:
    if not beta_enrollment_open():
        raise APIError(503, "signup_paused", "Beta invitations are currently paused.")
    try:
        email = EmailRequest(email=body.email).email
    except ValueError:
        raise APIError(422, "invalid_email", "Enter a valid email address.") from None
    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        if session.get(EmailIdentity, email):
            raise APIError(
                409, "already_registered", "This address already has an account."
            )
        statement = insert(EmailInvite).values(
            email=email,
            id=uuid4(),
            cohort=body.cohort,
            expires_at=now + timedelta(days=body.days),
        )
        row = session.scalars(
            statement.on_conflict_do_update(
                index_elements=[EmailInvite.email],
                set_={
                    "cohort": statement.excluded.cohort,
                    "expires_at": statement.excluded.expires_at,
                },
                where=EmailInvite.redeemed_at.is_(None),
            ).returning(EmailInvite)
        ).one_or_none()
        if row is None:
            raise APIError(
                409, "already_registered", "This address already has an account."
            )
        return invite_view(row, now)


@router.get("/admin/invites")
def list_invites(engine: Database, _operator: Operator) -> list[InviteView]:
    now = datetime.now(UTC)
    with Session(engine) as session:
        return [
            invite_view(row, now)
            for row in session.scalars(
                select(EmailInvite)
                .where(EmailInvite.cohort.is_not(None))
                .order_by(EmailInvite.expires_at.desc())
                .limit(50)
            )
        ]


@router.delete("/admin/invites/{invite_id}", status_code=204)
def expire_invite(invite_id: UUID, engine: Database, _operator: Operator) -> Response:
    with Session(engine) as session, session.begin():
        row = session.scalar(
            select(EmailInvite).where(EmailInvite.id == invite_id).with_for_update()
        )
        if row is None or row.cohort is None or row.redeemed_at is not None:
            raise APIError(
                404, "invite_missing", "An unredeemed invitation was not found."
            )
        row.expires_at = datetime.now(UTC)
    return Response(status_code=204)


def identity_for(
    session: Session, user_id: UUID, *, lock: bool = False
) -> EmailIdentity | None:
    statement = select(EmailIdentity).where(
        EmailIdentity.user_id == user_id, EmailIdentity.cohort.is_not(None)
    )
    return session.scalar(statement.with_for_update() if lock else statement)


@router.get("/analytics")
def analytics(engine: Database, account: Principal) -> AnalyticsView:
    with Session(engine) as session:
        identity = identity_for(session, account.user_id)
        return AnalyticsView(
            participant=identity is not None,
            enabled=bool(identity and identity.analytics_opted_in_at),
        )


@router.put("/analytics")
def set_analytics(body: Analytics, engine: Database, account: Principal) -> Analytics:
    with Session(engine) as session, session.begin():
        identity = identity_for(session, account.user_id, lock=True)
        if not identity:
            raise APIError(
                403,
                "participant_required",
                "Analytics are available for enrolled participants.",
            )
        if body.enabled:
            identity.analytics_opted_in_at = (
                identity.analytics_opted_in_at or datetime.now(UTC)
            )
        else:
            identity.analytics_opted_in_at = None
            session.execute(
                delete(BetaEvent).where(BetaEvent.user_id == account.user_id)
            )
    return body


@router.post("/events", status_code=204)
def event(body: EventInput, engine: Database, account: Principal) -> Response:
    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        identity = identity_for(session, account.user_id, lock=True)
        if identity and identity.analytics_opted_in_at:
            session.execute(
                insert(BetaEvent)
                .values(
                    user_id=account.user_id,
                    event=body.event,
                    day=now.date(),
                    recorded_at=now,
                )
                .on_conflict_do_nothing()
            )
    return Response(status_code=204)


@router.post("/reports", status_code=201)
def submit_report(
    body: Report, engine: Database, account: Principal
) -> dict[str, UUID]:
    enforce_limit(engine, f"beta-report:{account.user_id}", 5, seconds=86400)
    if not (body.comment or body.diagnostic_id or body.satisfaction):
        raise APIError(
            422,
            "empty_report",
            "Add a description, diagnostic ID or satisfaction rating.",
        )
    key = uuid4()
    severity = (
        "urgent"
        if body.category == "security_privacy"
        else "priority"
        if body.category in {"suspicious_listing", "bug", "opportunity_data"}
        else "normal"
    )
    with Session(engine) as session, session.begin():
        session.add(
            BetaResearch(
                user_id=account.user_id,
                kind="report",
                key=key,
                answers=body.model_dump(mode="json", exclude_none=True)
                | {"severity": severity},
                recorded_at=datetime.now(UTC),
            )
        )
    return {"id": key}


@router.put("/judgments/{opportunity_id}", status_code=204)
def judgment(
    opportunity_id: UUID, body: Judgment, engine: Database, account: Principal
) -> Response:
    answers = body.model_dump(exclude_none=True)
    if not answers:
        raise APIError(422, "empty_judgment", "Choose at least one answer.")
    if not search(
        engine,
        DiscoveryQuery(opportunity_id=opportunity_id, india_only=False, limit=1),
        status="all",
        display=True,
    ):
        raise APIError(404, "not_found", "The listing is unavailable.")
    for method in (Method.EVIDENCE, Method.KEYWORD):
        outcome = recommend(
            engine,
            account.user_id,
            method=method,
            limit=1,
            opportunity_ids=(opportunity_id,),
            exclude_irrelevant=False,
            persist_embeddings=False,
        )
        if outcome.results:
            answers[f"{method}_score"] = outcome.results[0].relevance_score
    values = {"answers": answers, "recorded_at": datetime.now(UTC)}
    with Session(engine) as session, session.begin():
        session.execute(
            insert(BetaResearch)
            .values(
                user_id=account.user_id, kind="judgment", key=opportunity_id, **values
            )
            .on_conflict_do_update(
                index_elements=[
                    BetaResearch.user_id,
                    BetaResearch.kind,
                    BetaResearch.key,
                ],
                set_=values,
            )
        )
    return Response(status_code=204)


@router.get("/admin/reports")
def reports(engine: Database, _operator: Operator) -> list[dict]:
    with Session(engine) as session:
        rows = session.scalars(
            select(BetaResearch)
            .where(BetaResearch.kind == "report")
            .order_by(BetaResearch.recorded_at.desc(), BetaResearch.key)
            .limit(50)
        )
        return [
            {"id": row.key, "received_at": row.recorded_at, **row.answers}
            for row in rows
        ]


def score_median(judgments, key, relevant):
    scores = [
        row[key] for row in judgments if key in row and row.get("relevant") is relevant
    ]
    return median(scores) if len(scores) >= 5 else None


@router.get("/admin/metrics")
def metrics(engine: Database, _operator: Operator) -> dict:
    now = datetime.now(UTC)
    cutoff = now - timedelta(days=90)
    with Session(engine) as session:
        cohorts: dict[str, Counter] = {}
        for cohort, expires_at, redeemed_at in session.execute(
            select(
                EmailInvite.cohort, EmailInvite.expires_at, EmailInvite.redeemed_at
            ).where(EmailInvite.cohort.is_not(None))
        ):
            c = cohorts.setdefault(cohort, Counter())
            c["invited"] += 1
            c[
                "registered"
                if redeemed_at
                else "active_invites"
                if expires_at > now
                else "expired"
            ] += 1
        people: dict[str, set[UUID]] = {}
        use_days: dict[UUID, set] = {}
        first_relevant = []
        joined = dict(
            session.execute(
                select(UserRow.id, UserRow.created_at)
                .join(EmailIdentity)
                .where(EmailIdentity.cohort.is_not(None))
            ).all()
        )
        events = session.execute(
            select(BetaEvent.user_id, BetaEvent.event, BetaEvent.recorded_at).where(
                BetaEvent.recorded_at >= cutoff
            )
        )
        weekly = set()
        for owner, name, date in events:
            people.setdefault(name, set()).add(owner)
            use_days.setdefault(owner, set()).add(date.date())
            if date >= now - timedelta(days=7):
                weekly.add(owner)
        report_counts = Counter()
        judgments = []
        for owner, kind, answers, recorded_at in session.execute(
            select(
                BetaResearch.user_id,
                BetaResearch.kind,
                BetaResearch.answers,
                BetaResearch.recorded_at,
            )
            .where(BetaResearch.recorded_at >= cutoff)
            .order_by(BetaResearch.recorded_at)
        ):
            if kind == "report":
                report_counts[answers["category"]] += 1
            elif owner in joined:
                judgments.append(answers)
                if answers.get("relevant") is True:
                    first_relevant.append(
                        (owner, (recorded_at - joined[owner]).total_seconds())
                    )
        times = list(dict(reversed(first_relevant)).values())
        paired = [
            row for row in judgments if "relevant" in row and "keyword_score" in row
        ]
        usage = session.execute(
            text("""
            SELECT count(*), count(*) FILTER (WHERE status = 'completed'),
                   coalesce(sum((usage->>'input_tokens')::bigint), 0),
                   coalesce(sum((usage->>'output_tokens')::bigint), 0)
            FROM agent_runs JOIN email_identities USING (user_id)
            WHERE started_at >= :cutoff AND cohort IS NOT NULL
        """),
            {"cutoff": cutoff},
        ).one()
        opted_in = session.scalar(
            select(func.count())
            .select_from(EmailIdentity)
            .where(
                EmailIdentity.cohort.is_not(None),
                EmailIdentity.analytics_opted_in_at.is_not(None),
            )
        )
    return {
        "cohorts": cohorts,
        "window_days": 90,
        "registered": len(joined),
        "opted_in": opted_in,
        "participants_by_event": {key: len(value) for key, value in people.items()},
        "weekly_active": len(weekly),
        "returning": sum(len(days) > 1 for days in use_days.values()),
        "time_to_first_relevant": {
            "participants": len(times),
            "median_seconds": round(median(times)) if len(times) >= 5 else None,
        },
        "judgments": {
            "responses": len(judgments),
            "relevance_responses": sum("relevant" in row for row in judgments),
            "relevant": sum(row.get("relevant") is True for row in judgments),
            "previously_unseen_relevant": sum(
                row.get("relevant") is True and row.get("seen_before") is False
                for row in judgments
            ),
            "reasons": Counter(row["reason"] for row in judgments if row.get("reason")),
            "rated_with_keyword_score": len(paired),
            "rated_with_evidence_score": sum(
                "relevant" in row and "evidence_score" in row for row in judgments
            ),
            "median_evidence_relevant": score_median(judgments, "evidence_score", True),
            "median_evidence_irrelevant": score_median(
                judgments, "evidence_score", False
            ),
            "median_keyword_relevant": median(
                [row["keyword_score"] for row in paired if row["relevant"]]
            )
            if sum(row["relevant"] for row in paired) >= 5
            else None,
            "median_keyword_irrelevant": median(
                [row["keyword_score"] for row in paired if not row["relevant"]]
            )
            if sum(not row["relevant"] for row in paired) >= 5
            else None,
        },
        "reports_by_category": report_counts,
        "feedback": operator_summary(engine, participant_ids=tuple(joined)),
        "source_coverage": {
            key: value
            for key, value in coverage(engine).items()
            if key != "recent_source_errors"
        },
        "agent": {
            "runs": usage[0],
            "completed": usage[1],
            "input_tokens": usage[2],
            "output_tokens": usage[3],
            "provider_cost_usd": None,
        },
        "database_health": "reachable",
        "enrollment_open": beta_enrollment_open(),
        "launch_gate": "hold",
    }


def prune() -> tuple[int, int]:
    engine = open_database()
    cutoff = datetime.now(UTC) - timedelta(days=90)
    try:
        with Session(engine) as session, session.begin():
            events = session.execute(
                delete(BetaEvent).where(BetaEvent.recorded_at < cutoff)
            )
            research = session.execute(
                delete(BetaResearch).where(BetaResearch.recorded_at < cutoff)
            )
            return events.rowcount, research.rowcount
    finally:
        engine.dispose()


if __name__ == "__main__":
    if sys.argv[1:] != ["prune"]:
        raise SystemExit("Use python -m nextmove_ai.api.beta_research prune.")
    events, research = prune()
    print(
        f"Removed {events} expired activity rows and {research} expired research responses."
    )
