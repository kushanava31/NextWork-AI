"""Operator decisions, source health, coverage, and removal."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from nextmove_ai.applications.schema import ApplicationRow
from nextmove_ai.automation.schema import Notification, RecommendationSnapshot
from nextmove_ai.discovery.models import Board
from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.growth.schema import GrowthChunk
from nextmove_ai.recommendations.schema import OpportunityEmbedding
from nextmove_ai.storage.database import lock_writes
from nextmove_ai.storage.identity import normalized_text
from nextmove_ai.storage.ingestion import _refresh_canonical, _register_board
from nextmove_ai.storage.queries import search
from nextmove_ai.storage.schema import (
    IngestionError,
    IngestionRun,
    OpportunityCheck,
    OpportunityRow,
    OpportunitySourceRow,
    Source,
    SourceBoard,
)

from .access import grant_for, written_permission
from .models import PermissionDecision
from .programmes import PROGRAMME_PROVIDER, programme_counts
from .schema import (
    CoverageSnapshot,
    Programme,
    SourceCandidate,
    SourceEvent,
    SourcePermission,
)


def _remove_attributions(session: Session, predicate) -> int:
    records = session.execute(
        select(OpportunitySourceRow.id, OpportunitySourceRow.opportunity_id).where(
            predicate
        )
    ).all()
    if not records:
        return 0
    ids = {record.id for record in records}
    affected = {record.opportunity_id for record in records}
    session.execute(
        delete(OpportunityCheck).where(OpportunityCheck.opportunity_source_id.in_(ids))
    )
    session.execute(
        delete(OpportunitySourceRow).where(OpportunitySourceRow.id.in_(ids))
    )
    for model in (GrowthChunk, OpportunityEmbedding):
        session.execute(delete(model).where(model.opportunity_id.in_(affected)))
    # Preserve unaffected entries and notifications when a source is removed.
    removed_ids = {str(identifier) for identifier in affected}
    for snapshot in session.scalars(select(RecommendationSnapshot).with_for_update()):
        retained = [
            entry
            for entry in snapshot.entries
            if entry.get("opportunity_id") not in removed_ids
        ]
        if retained != snapshot.entries:
            snapshot.entries = retained
    for note in session.scalars(
        select(Notification).where(Notification.kind == "briefing").with_for_update()
    ):
        entries = note.payload.get("recommendations", [])
        retained = [
            entry for entry in entries if entry.get("opportunity_id") not in removed_ids
        ]
        if retained != entries:
            note.payload = {**note.payload, "recommendations": retained}
    remaining = set(
        session.scalars(
            select(OpportunitySourceRow.opportunity_id).where(
                OpportunitySourceRow.opportunity_id.in_(affected)
            )
        )
    )
    _refresh_canonical(session, remaining)
    empty = affected - remaining
    in_history = exists().where(ApplicationRow.opportunity_id == OpportunityRow.id)
    session.execute(
        delete(OpportunityRow).where(OpportunityRow.id.in_(empty), ~in_history)
    )
    # Application history keeps its identity, without a catalogue-facing source row.
    session.execute(
        update(OpportunityRow)
        .where(OpportunityRow.id.in_(empty), in_history)
        .values(
            title="Removed listing",
            location=None,
            country=None,
            india_locations=[],
            employment_type="unknown",
            career_stage="unknown",
            fresher_eligible=None,
            canonical_application_url="",
            canonical_source_url="",
            status="unavailable",
        )
    )
    return len(records)


def decide(engine: Engine, key: str, decision: PermissionDecision, actor: UUID) -> dict:
    now = datetime.now(UTC)
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        candidate = session.get(SourceCandidate, key)
        if candidate is None:
            raise LookupError("Unknown source candidate.")
        if decision.status == "authorized":
            if (
                not candidate.verified_at
                or not decision.expires_at
                or decision.expires_at <= now
            ):
                raise ValueError(
                    "Authorization requires a verified board and a future expiry."
                )
            if candidate.board_id is None and candidate.provider != PROGRAMME_PROVIDER:
                board = Board.model_validate(candidate.board)
                previous = session.scalar(
                    select(SourceBoard)
                    .join(Source)
                    .where(
                        Source.provider == board.provider,
                        SourceBoard.slug == board.slug,
                        SourceBoard.region == candidate.region,
                    )
                )
                if previous:
                    stored = Board.model_validate(previous.configuration)
                    if normalized_text(stored.company) != normalized_text(
                        board.company
                    ):
                        raise ValueError(
                            "Board conflicts with an existing employer. Resolve the identity before approving."
                        )
                candidate.board_id = (previous or _register_board(session, board)).id

        previous_permission = session.get(SourcePermission, key)
        document = decision.model_dump(mode="json")
        document["fields"] = sorted(decision.fields)
        if previous_permission and previous_permission.policy == document:
            return {"key": key, "permission": decision.status, "removed": 0}

        removed = session.execute(
            delete(Programme).where(Programme.candidate_key == key)
        ).rowcount
        if candidate.board_id:
            removed = _remove_attributions(
                session, OpportunitySourceRow.board_id == candidate.board_id
            )
            session.execute(
                update(IngestionError)
                .where(
                    IngestionError.run_id.in_(
                        select(IngestionRun.id).where(
                            IngestionRun.board_id == candidate.board_id
                        )
                    )
                )
                .values(raw_record=None)
            )
        session.merge(
            SourcePermission(
                candidate_key=key,
                status=decision.status,
                reference=decision.reference,
                actor=actor,
                updated_at=now,
                expires_at=decision.expires_at,
                policy=document,
            )
        )
        session.add(
            SourceEvent(
                candidate_key=key,
                occurred_at=now,
                kind="permission",
                evidence={"actor": str(actor), **document, "removed": removed},
            )
        )
        return {"key": key, "permission": decision.status, "removed": removed}


def purge_expired(engine: Engine) -> int:
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        programmes = session.execute(
            delete(Programme).where(Programme.retain_until <= func.now())
        ).rowcount
        return programmes + _remove_attributions(
            session, OpportunitySourceRow.retain_until <= func.now()
        )


def registered_boards(
    engine: Engine, *, due_limit: int | None = None
) -> tuple[Board, ...]:
    now = datetime.now(UTC)
    last_run = (
        select(func.max(IngestionRun.started_at))
        .where(IngestionRun.board_id == SourceBoard.id)
        .correlate(SourceBoard)
        .scalar_subquery()
    )
    with Session(engine) as session:
        configured = session.execute(
            select(
                SourceBoard.id, SourceBoard.configuration, last_run.label("last_run")
            )
            .where(
                SourceBoard.id.in_(
                    select(SourceCandidate.board_id).where(
                        SourceCandidate.board_id.is_not(None)
                    )
                )
            )
            .order_by(last_run.asc().nulls_first(), SourceBoard.key)
        )
        boards = []
        for board_id, configuration, last_started in configured:
            allowed, policy = grant_for(session, board_id, now)
            if not allowed or not policy:
                continue
            if (
                due_limit
                and last_started
                and last_started > now - timedelta(minutes=policy.refresh_minutes)
            ):
                continue
            boards.append(Board.model_validate(configuration))
            if due_limit and len(boards) >= due_limit:
                break
        return tuple(boards)


def source_records(engine: Engine, *, limit: int = 100, offset: int = 0) -> list[dict]:
    with Session(engine) as session:
        candidates = session.scalars(
            select(SourceCandidate)
            .order_by(SourceCandidate.key)
            .limit(limit)
            .offset(offset)
        )
        result = []
        for candidate in candidates:
            permission = session.get(SourcePermission, candidate.key)
            recent = (
                list(
                    session.scalars(
                        select(IngestionRun)
                        .where(
                            IngestionRun.board_id == candidate.board_id,
                        )
                        .order_by(IngestionRun.id.desc())
                        .limit(5)
                    )
                )
                if candidate.board_id
                else []
            )
            validation = candidate.evidence.get("last_validation", {})
            allowed = (
                written_permission(session, candidate, datetime.now(UTC)) is not None
            )
            successes, failures = session.execute(
                select(
                    func.max(IngestionRun.finished_at).filter(
                        IngestionRun.status == "ok"
                    ),
                    func.max(IngestionRun.finished_at).filter(
                        IngestionRun.status.in_(("partial", "failed"))
                    ),
                ).where(IngestionRun.board_id == candidate.board_id)
            ).one()
            latest = recent[0].status if recent else validation.get("state", "untested")
            result.append(
                {
                    "key": candidate.key,
                    "company": candidate.board["company"],
                    "domain": candidate.official_domain,
                    "provider": candidate.provider,
                    "slug": candidate.slug,
                    "career_url": candidate.career_url,
                    "discovered_at": candidate.discovered_at,
                    "verified_at": candidate.verified_at,
                    "state": candidate.state,
                    "allowed": allowed,
                    "health": latest,
                    "last_successful_ingestion": successes,
                    "last_failed_or_partial_ingestion": failures,
                    "evidence": candidate.evidence,
                    "permission": permission.policy if permission else None,
                    "ingestion": [
                        {
                            "id": run.id,
                            "status": run.status,
                            "raw_count": run.raw_count,
                            "seen": run.seen_count,
                            "started_at": run.started_at,
                            "finished_at": run.finished_at,
                        }
                        for run in recent
                    ],
                }
            )
        return result


def coverage(engine: Engine) -> dict:
    rows = search(engine, DiscoveryQuery(india_only=False, limit=0), status="all")
    active = [row for row in rows if row["status"] == "active"]
    india = [row for row in active if row["india_locations"]]
    now = datetime.now(UTC)
    with Session(engine) as session:
        sources = list(
            session.scalars(
                select(SourceCandidate).where(
                    SourceCandidate.provider != PROGRAMME_PROVIDER
                )
            )
        )
        organizers = list(
            session.scalars(
                select(SourceCandidate).where(
                    SourceCandidate.provider == PROGRAMME_PROVIDER
                )
            )
        )
        authorized_organizers = sum(
            written_permission(session, row, now) is not None for row in organizers
        )
        active_programmes, india_programmes, programme_categories = programme_counts(
            session
        )
        authorized = [
            row
            for row in sources
            if row.board_id and grant_for(session, row.board_id, now)[0]
        ]
        samples = session.execute(
            select(IngestionRun.status, func.count(), func.sum(IngestionRun.raw_count))
            .where(
                IngestionRun.status.in_(("ok", "partial", "failed")),
                IngestionRun.finished_at > now - timedelta(days=7),
                IngestionRun.board_id.in_([row.board_id for row in authorized]),
            )
            .group_by(IngestionRun.status)
        ).all()
        by_status = {status: count for status, count, _ in samples}
        failures = session.execute(
            select(IngestionError.run_id, IngestionError.kind, IngestionError.message)
            .where(
                IngestionError.run_id.in_(
                    select(IngestionRun.id).where(
                        IngestionRun.board_id.in_([row.board_id for row in authorized])
                    )
                )
            )
            .order_by(IngestionError.id.desc())
            .limit(20)
        ).all()
    counts = sum(by_status.values())
    attributions = sum(len(row["sources"]) for row in rows)
    india_today = now.astimezone(ZoneInfo("Asia/Kolkata")).date()
    known_deadlines = [
        row["structured_requirements"].application_deadline
        for row in rows
        if row["structured_requirements"].application_deadline is not None
    ]
    expired_deadlines = sum(deadline < india_today for deadline in known_deadlines)
    unavailable = len(rows) - len(active)
    return {
        "observed_at": now.isoformat(),
        "scope": "Collected, eligible source coverage only. This sample does not represent the Indian job market.",
        "candidate_employers": len({row.employer_key for row in sources}),
        "candidate_boards": len(sources),
        "programme_sources": len(organizers),
        "authorized_programme_sources": authorized_organizers,
        "active_programmes": active_programmes,
        "india_programmes": india_programmes,
        "programmes_by_category": programme_categories,
        "verified_boards": sum(row.verified_at is not None for row in sources),
        "authorized_boards": len(authorized),
        "tested_boards": sum("last_validation" in row.evidence for row in sources),
        "rejected_boards": sum(
            row.evidence.get("last_validation", {}).get("state") == "unhealthy"
            for row in sources
        ),
        "boards_awaiting_authorization": sum(
            row.verified_at is not None and row not in authorized for row in sources
        ),
        "active_ingestion_boards": len(
            {
                source["board"]
                for row in active
                for source in row["sources"]
                if source["available"]
            }
        ),
        "retrieved_records_7d": sum(total or 0 for _, _, total in samples),
        "unique_listings": len(rows),
        "active_listings": len(active),
        "india_based": len(india),
        "india_internships": sum(row["career_stage"] == "internship" for row in india),
        "india_freshers": sum(row["fresher_eligible"] is True for row in india),
        "remote_india": sum("remote-india" in row["india_locations"] for row in india),
        "by_city": dict(
            Counter(place for row in india for place in row["india_locations"])
        ),
        "by_category": dict(Counter(row["category"] for row in active)),
        "by_source": dict(
            Counter(source["board"] for row in rows for source in row["sources"])
        ),
        "duplicate_rate": (attributions - len(rows)) / attributions
        if attributions
        else None,
        "unavailable_rate": unavailable / len(rows) if rows else None,
        "listings_with_explicit_deadline": len(known_deadlines),
        "expired_deadline_rate": expired_deadlines / len(known_deadlines)
        if known_deadlines
        else None,
        "source_failure_rate_7d": by_status.get("failed", 0) / counts
        if counts
        else None,
        "ingestion_outcomes_7d": by_status,
        "recent_source_errors": [
            {"run_id": run, "kind": kind, "message": message}
            for run, kind, message in failures
        ],
        "freshness_days": dict(
            Counter(
                "0–1"
                if now - row["last_seen_at"] < timedelta(days=2)
                else "2–6"
                if now - row["last_seen_at"] < timedelta(days=7)
                else "7+"
                for row in active
            )
        ),
    }


def store_coverage(engine: Engine, slot: str) -> dict:
    report = coverage(engine)
    with engine.begin() as connection:
        connection.execute(
            insert(CoverageSnapshot)
            .values(slot=slot, recorded_at=datetime.now(UTC), metrics=report)
            .on_conflict_do_nothing(index_elements=[CoverageSnapshot.slot])
        )
        return connection.scalar(
            select(CoverageSnapshot.metrics).where(CoverageSnapshot.slot == slot)
        )
