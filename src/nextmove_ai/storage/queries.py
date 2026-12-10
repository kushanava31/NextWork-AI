"""Database-backed search, catalogue statistics, and revalidation targets."""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, Numeric, case, cast, exists, func, or_, select, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from nextmove_ai.discovery.categories import category
from nextmove_ai.discovery.models import Board, Opportunity
from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.source_intelligence.access import visible_source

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
            .where(
                exists().where(
                    OpportunitySourceRow.board_id == SourceBoard.id, visible_source()
                )
            )
            .order_by(SourceBoard.id)
        )
        return tuple(Board.model_validate(row) for row in session.scalars(statement))


def search(
    engine: Engine,
    query: DiscoveryQuery,
    *,
    status: str,
    include_raw: bool = False,
    display: bool = False,
) -> list[dict]:
    # A materialized canonical row can still refer to an expired attribution.
    # Select and filter the preferred readable source in this read transaction.
    preferred = (
        select(OpportunitySourceRow.normalized, OpportunitySourceRow.available)
        .where(
            OpportunitySourceRow.opportunity_id == OpportunityRow.id, visible_source()
        )
        .order_by(
            OpportunitySourceRow.available.desc(),
            OpportunitySourceRow.misses,
            OpportunitySourceRow.id,
        )
        .limit(1)
        .correlate(OpportunityRow)
        .lateral()
    )
    statement = (
        select(OpportunityRow, Company.name)
        .join(Company, Company.id == OpportunityRow.company_id)
        .join(preferred, true())
    )
    if status != "all":
        statement = statement.where(preferred.c.available.is_(status == "active"))
    if query.categories:
        statement = statement.where(
            preferred.c.normalized["category"].as_string().in_(query.categories)
        )
    if query.india_only or query.locations:
        places = OpportunitySourceRow.normalized["india_locations"]
        matching_place = (
            or_(*(places.contains([str(city)]) for city in query.locations))
            if query.locations
            else func.jsonb_array_length(places) > 0
        )
        statement = statement.where(
            exists(
                select(1)
                .select_from(OpportunitySourceRow)
                .where(
                    OpportunitySourceRow.opportunity_id == OpportunityRow.id,
                    OpportunitySourceRow.available == preferred.c.available,
                    visible_source(),
                    matching_place,
                )
                .correlate(OpportunityRow, preferred)
            )
        )
    if query.min_monthly_stipend_inr:
        amounts = (
            func.jsonb_array_elements(preferred.c.normalized["compensation"])
            .table_valued("value")
            .render_derived()
        )
        pay = cast(amounts.c.value, JSONB)
        minimum = pay["minimum"].as_string()
        safe_minimum = case(
            (minimum.op("~")(r"^\d+(\.\d+)?$"), cast(minimum, Numeric)), else_=None
        )
        statement = statement.where(
            exists(
                select(1)
                .select_from(amounts)
                .where(
                    pay["currency"].as_string() == "INR",
                    pay["interval"].as_string().in_(("month", "monthly")),
                    safe_minimum >= query.min_monthly_stipend_inr,
                )
                .correlate(preferred)
            )
        )
    if query.stage == "fresher":
        statement = statement.where(
            preferred.c.normalized["fresher_eligible"].as_boolean().is_(True)
        )
    elif query.stage:
        statement = statement.where(
            preferred.c.normalized["career_stage"].as_string() == query.stage
        )
    if query.opportunity_ids is not None:
        statement = statement.where(OpportunityRow.id.in_(query.opportunity_ids))
    if query.opportunity_id:
        statement = statement.where(OpportunityRow.id == query.opportunity_id)
    if query.text:
        label = func.concat(
            preferred.c.normalized["title"].as_string(), " ", Company.name
        )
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
                    select(
                        OpportunitySourceRow,
                        SourceBoard.key,
                        Source.provider,
                        visible_source(indexing=True).label("indexable"),
                    )
                    .select_from(OpportunitySourceRow)
                    .join(SourceBoard, SourceBoard.id == OpportunitySourceRow.board_id)
                    .join(Source, Source.id == SourceBoard.source_id)
                    .where(
                        visible_source(),
                        OpportunitySourceRow.opportunity_id.in_(
                            [row.id for row, _ in rows]
                        ),
                    )
                    .order_by(
                        OpportunitySourceRow.available.desc(),
                        OpportunitySourceRow.misses,
                        OpportunitySourceRow.id,
                    )
                )
                for attribution, key, provider, indexable in linked:
                    sources.setdefault(attribution.opportunity_id, []).append(
                        (attribution, key, provider, indexable)
                    )
            return [
                _search_record(
                    row, company, sources[row.id], cutoff, include_raw, display
                )
                for row, company in rows
            ]


def _search_record(
    row: OpportunityRow,
    company: str,
    sources: list[tuple[OpportunitySourceRow, str, str, bool]],
    cutoff: datetime,
    include_raw: bool,
    display: bool,
) -> dict:
    preferred = Opportunity.model_validate(sources[0][0].normalized)
    active = sources[0][0].available
    last_seen = max(link.last_seen_at for link, _, _, _ in sources)
    result = {
        "id": row.id,
        "company": company,
        "title": preferred.title,
        "description": preferred.description if display or sources[0][3] else None,
        "location": preferred.location,
        "locations": preferred.model_dump(mode="json")["locations"],
        "country": preferred.country,
        "india_locations": sorted(
            {
                location
                for link, _, _, _ in sources
                if link.available == active
                for location in link.normalized["india_locations"]
            }
        ),
        "employment_type": preferred.employment_type,
        "career_stage": preferred.career_stage,
        "structured_requirements": preferred.structured_requirements,
        "category": preferred.category
        or category(
            preferred.title,
            preferred.career_stage,
            preferred.fresher_eligible,
            preferred.description if sources[0][3] else None,
        ),
        "fresher_eligible": preferred.fresher_eligible,
        "work_mode": preferred.work_mode,
        "compensation": preferred.model_dump(mode="json")["compensation"],
        "required_experience": preferred.required_experience,
        "eligibility_requirements": preferred.eligibility_requirements,
        "published_at": preferred.published_at,
        "application_url": sources[0][0].application_url,
        "source_url": sources[0][0].source_url,
        "status": "active" if active else "unavailable",
        "stale": last_seen < cutoff,
        "first_seen_at": min(link.first_seen_at for link, _, _, _ in sources),
        "last_seen_at": last_seen,
        "last_checked_at": max(link.last_checked_at for link, _, _, _ in sources),
        "sources": [],
    }
    for source, key, provider, _ in sources:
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
