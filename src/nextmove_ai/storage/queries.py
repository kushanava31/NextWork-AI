"""Database-backed search, catalogue statistics, and revalidation targets."""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, exists, func, select
from sqlalchemy.orm import Session

from nextmove_ai.discovery.models import Board, Opportunity
from nextmove_ai.discovery.service import DiscoveryQuery

from .schema import (
    Company,
    IngestionError,
    IngestionRun,
    OpportunityCheck,
    OpportunityRow,
    OpportunitySourceRow,
    Source,
    SourceBoard,
)

_STALE_AFTER = timedelta(days=7)


def revalidation_boards(engine: Engine) -> tuple[Board, ...]:
    with Session(engine) as session:
        statement = (
            select(SourceBoard.configuration)
            .where(exists().where(OpportunitySourceRow.board_id == SourceBoard.id))
            .order_by(SourceBoard.id)
        )
        return tuple(Board.model_validate(row) for row in session.scalars(statement))


def search(
    engine: Engine, query: DiscoveryQuery, *, status: str, include_raw: bool = False
) -> list[dict]:
    statement = select(OpportunityRow, Company.name).join(
        Company, Company.id == OpportunityRow.company_id
    )
    if status != "all":
        statement = statement.where(OpportunityRow.status == status)
    if query.india_only:
        statement = statement.where(
            func.cardinality(OpportunityRow.india_locations) > 0
        )
    if query.locations:
        statement = statement.where(
            OpportunityRow.india_locations.overlap(list(query.locations))
        )
    if query.stage == "fresher":
        statement = statement.where(OpportunityRow.fresher_eligible.is_(True))
    elif query.stage:
        statement = statement.where(OpportunityRow.career_stage == query.stage)
    if query.opportunity_ids is not None:
        statement = statement.where(OpportunityRow.id.in_(query.opportunity_ids))
    if query.opportunity_id:
        statement = statement.where(OpportunityRow.id == query.opportunity_id)
    if query.text:
        label = func.concat(OpportunityRow.title, " ", Company.name)
        statement = statement.where(label.icontains(query.text, autoescape=True))

    statement = statement.order_by(
        OpportunityRow.last_seen_at.desc(), OpportunityRow.id
    )
    if query.limit:
        statement = statement.limit(query.limit)
    if query.offset:
        statement = statement.offset(query.offset)
    cutoff = datetime.now(UTC) - _STALE_AFTER
    with engine.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as connection:
        with Session(connection) as session:
            rows = session.execute(statement).all()
            sources: dict = {}
            if rows:
                linked = session.execute(
                    select(OpportunitySourceRow, SourceBoard.key, Source.provider)
                    .select_from(OpportunitySourceRow)
                    .join(SourceBoard, SourceBoard.id == OpportunitySourceRow.board_id)
                    .join(Source, Source.id == SourceBoard.source_id)
                    .where(
                        OpportunitySourceRow.opportunity_id.in_(
                            [row.id for row, _ in rows]
                        )
                    )
                    .order_by(
                        OpportunitySourceRow.available.desc(),
                        OpportunitySourceRow.misses,
                        OpportunitySourceRow.id,
                    )
                )
                for attribution, key, provider in linked:
                    sources.setdefault(attribution.opportunity_id, []).append(
                        (attribution, key, provider)
                    )
            return [
                _search_record(row, company, sources[row.id], cutoff, include_raw)
                for row, company in rows
            ]


def _search_record(
    row: OpportunityRow,
    company: str,
    sources: list[tuple[OpportunitySourceRow, str, str]],
    cutoff: datetime,
    include_raw: bool,
) -> dict:
    preferred = Opportunity.model_validate(sources[0][0].normalized)
    result = {
        "id": row.id,
        "company": company,
        "title": row.title,
        "description": preferred.description,
        "location": row.location,
        "locations": preferred.model_dump(mode="json")["locations"],
        "country": row.country,
        "india_locations": row.india_locations,
        "employment_type": row.employment_type,
        "career_stage": row.career_stage,
        "fresher_eligible": row.fresher_eligible,
        "work_mode": preferred.work_mode,
        "compensation": preferred.model_dump(mode="json")["compensation"],
        "required_experience": preferred.required_experience,
        "eligibility_requirements": preferred.eligibility_requirements,
        "published_at": preferred.published_at,
        "application_url": row.canonical_application_url,
        "source_url": row.canonical_source_url,
        "status": row.status,
        "stale": row.last_seen_at < cutoff,
        "first_seen_at": row.first_seen_at,
        "last_seen_at": row.last_seen_at,
        "last_checked_at": row.last_checked_at,
        "sources": [],
    }
    for source, key, provider in sources:
        record = {
            "provider": provider,
            "board": key,
            "external_id": source.external_id,
            "source_url": source.source_url,
            "application_url": source.application_url,
            "board_url": source.normalized["board_url"],
            "api_url": source.normalized["api_url"],
            "available": source.available,
            "consecutive_misses": source.misses,
            "first_seen_at": source.first_seen_at,
            "last_seen_at": source.last_seen_at,
            "last_checked_at": source.last_checked_at,
        }
        if include_raw:
            record["raw_record"] = json.loads(source.raw_record)
        result["sources"].append(record)
    return result


def statistics(engine: Engine) -> dict:
    cutoff = datetime.now(UTC) - _STALE_AFTER
    tables = (
        Company,
        Source,
        SourceBoard,
        OpportunityRow,
        OpportunitySourceRow,
        OpportunityCheck,
        IngestionRun,
        IngestionError,
    )
    with engine.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as connection:
        with Session(connection) as session:
            totals = {
                table.__tablename__: session.scalar(
                    select(func.count()).select_from(table)
                )
                for table in tables
            }
            statuses = dict(
                session.execute(
                    select(OpportunityRow.status, func.count()).group_by(
                        OpportunityRow.status
                    )
                ).all()
            )
            stale_active = session.scalar(
                select(func.count())
                .select_from(OpportunityRow)
                .where(
                    OpportunityRow.status == "active",
                    OpportunityRow.last_seen_at < cutoff,
                )
            )
            providers = session.execute(
                select(
                    Source.provider,
                    func.count(func.distinct(SourceBoard.id)),
                    func.count(OpportunitySourceRow.id),
                    func.count(OpportunitySourceRow.id).filter(
                        OpportunitySourceRow.available
                    ),
                )
                .select_from(Source)
                .outerjoin(SourceBoard, SourceBoard.source_id == Source.id)
                .outerjoin(
                    OpportunitySourceRow,
                    OpportunitySourceRow.board_id == SourceBoard.id,
                )
                .group_by(Source.provider)
                .order_by(Source.provider)
            ).all()
            runs = session.execute(
                select(IngestionRun, SourceBoard.key)
                .join(SourceBoard, SourceBoard.id == IngestionRun.board_id)
                .order_by(IngestionRun.id.desc())
                .limit(10)
            ).all()
            errors = session.execute(
                select(
                    IngestionError.run_id, IngestionError.kind, IngestionError.message
                )
                .order_by(IngestionError.id.desc())
                .limit(10)
            ).all()
    return {
        "totals": totals,
        "active": statuses.get("active", 0),
        "unavailable": statuses.get("unavailable", 0),
        "stale_active": stale_active,
        "stale_after_days": _STALE_AFTER.days,
        "providers": [
            {
                "provider": provider,
                "boards": boards,
                "listings": count,
                "available": available,
            }
            for provider, boards, count, available in providers
        ],
        "recent_runs": [
            {
                "id": run.id,
                "board": key,
                "mode": run.mode,
                "status": run.status,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "raw_count": run.raw_count,
                "seen_count": run.seen_count,
                "missing_count": run.missing_count,
            }
            for run, key in runs
        ],
        "recent_errors": [
            {"run_id": run_id, "kind": kind, "message": message}
            for run_id, kind, message in errors
        ],
    }
