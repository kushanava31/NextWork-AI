"""Collect complete board snapshots and write transactional, auditable database updates."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Literal
from uuid import UUID

from sqlalchemy import Engine, exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from nextmove_ai.discovery.models import Board, Opportunity
from nextmove_ai.discovery.service import (
    BoardSnapshot,
    CollectedPosting,
    collect_boards,
)
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.source_intelligence.access import (
    expiry,
    grant_for,
    project_posting,
    redact,
    visible_source,
)
from nextmove_ai.source_intelligence.schema import SourceCandidate, SourcePermission

from .database import lock_writes
from .identity import (
    application_url_key,
    company_identity,
    cross_source_key,
    normalized_text,
    raw_json,
)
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

Mode = Literal["import", "revalidate"]
_MISSES_TO_CLOSE = 2
_MATCH_WINDOW = timedelta(days=7)


@dataclass(frozen=True)
class RunResult:
    id: int
    board: str
    status: str
    raw_count: int
    seen_count: int
    missing_count: int
    errors: tuple[str, ...]


def _register_board(session: Session, board: Board) -> SourceBoard:
    company_key = company_identity(board)
    session.execute(
        insert(Company)
        .values(identity_key=company_key, name=" ".join(board.company.split()))
        .on_conflict_do_nothing(index_elements=[Company.identity_key])
    )
    company_id = session.scalars(
        select(Company.id).where(Company.identity_key == company_key)
    ).one()
    session.execute(
        insert(Source)
        .values(provider=board.provider)
        .on_conflict_do_nothing(index_elements=[Source.provider])
    )
    source_id = session.scalars(
        select(Source.id).where(Source.provider == board.provider)
    ).one()

    region = "eu" if board.lever_eu else "global"
    key = board.key.casefold()
    stored = session.scalar(
        select(SourceBoard).where(
            SourceBoard.source_id == source_id,
            SourceBoard.region == region,
            SourceBoard.slug == board.slug,
        )
    )
    configuration = board.model_dump(mode="json")
    if stored:
        if stored.key != key or stored.company_id != company_id:
            raise ValueError(
                f"Board '{board.key}' conflicts with its stored key or company identity."
            )
        if not session.scalar(
            select(exists().where(SourceCandidate.board_id == stored.id))
        ):
            stored.configuration = configuration
        return stored
    if session.scalar(select(SourceBoard.id).where(SourceBoard.key == key)) is not None:
        raise ValueError(
            f"The board key '{board.key}' already belongs to another board."
        )

    stored = SourceBoard(
        source_id=source_id,
        company_id=company_id,
        key=key,
        region=region,
        slug=board.slug,
        configuration=configuration,
    )
    session.add(stored)
    session.flush()
    return stored


def begin_runs(engine: Engine, boards: tuple[Board, ...], mode: Mode) -> list[int]:
    """Register immutable board identities and record runs before requesting remote data."""
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        runs = []
        for board in boards:
            stored = _register_board(session, board)
            now = datetime.now(UTC)
            allowed, policy = grant_for(session, stored.id, now)
            if not allowed:
                continue
            if policy and session.scalar(
                select(
                    exists().where(
                        IngestionRun.board_id == stored.id,
                        IngestionRun.started_at
                        > now - timedelta(minutes=policy.refresh_minutes),
                    )
                )
            ):
                continue
            run = IngestionRun(
                board_id=stored.id,
                mode=mode,
                status="running",
                started_at=datetime.now(UTC),
                raw_count=0,
                seen_count=0,
                missing_count=0,
            )
            session.add(run)
            runs.append(run)
        session.flush()
        return [run.id for run in runs]


def _candidate_ids(
    session: Session,
    board: SourceBoard,
    posting: Opportunity,
    url_key: str | None,
    match_key: str | None,
) -> set[UUID]:
    candidates = (
        select(OpportunitySourceRow)
        .join(OpportunityRow)
        .where(
            OpportunityRow.company_id == board.company_id,
            OpportunitySourceRow.board_id != board.id,
            visible_source(),
        )
    )
    if url_key:
        exact = {
            candidate.opportunity_id
            for candidate in session.scalars(
                candidates.where(OpportunitySourceRow.url_key == url_key)
            )
            if normalized_text(candidate.normalized["title"])
            == normalized_text(posting.title)
        }
        if exact:
            return exact
    if not match_key:
        return set()

    approximate = candidates.join(
        SourceBoard, SourceBoard.id == OpportunitySourceRow.board_id
    ).where(
        SourceBoard.source_id != board.source_id,
        OpportunitySourceRow.match_key == match_key,
        OpportunitySourceRow.available.is_(True),
        OpportunitySourceRow.misses == 0,
        OpportunitySourceRow.last_seen_at.between(
            posting.retrieved_at - _MATCH_WINDOW, posting.retrieved_at + _MATCH_WINDOW
        ),
    )
    compatible = set()
    for candidate in session.scalars(approximate):
        published = Opportunity.model_validate(candidate.normalized).published_at
        if (
            published
            and posting.published_at
            and abs(published - posting.published_at) > _MATCH_WINDOW
        ):
            continue
        compatible.add(candidate.opportunity_id)
    return compatible


def _assign_opportunity(
    session: Session,
    board: SourceBoard,
    posting: Opportunity,
    url_key: str | None,
    match_key: str | None,
) -> UUID:
    candidates = _candidate_ids(session, board, posting, url_key, match_key)
    if len(candidates) == 1:
        candidate = next(iter(candidates))
        in_board = session.scalar(
            select(
                exists().where(
                    OpportunitySourceRow.opportunity_id == candidate,
                    OpportunitySourceRow.board_id == board.id,
                )
            )
        )
        if not in_board:
            return candidate

    # A retained application can keep an empty identity row after a source purge.
    if session.get(OpportunityRow, posting.id) is not None:
        return posting.id
    session.add(
        OpportunityRow(
            id=posting.id,
            company_id=board.company_id,
            title=posting.title,
            location=posting.location,
            country=posting.country,
            india_locations=list(posting.india_locations),
            employment_type=posting.employment_type,
            career_stage=posting.career_stage,
            fresher_eligible=posting.fresher_eligible,
            canonical_application_url=str(posting.application_url),
            canonical_source_url=str(posting.source_url),
            status="active",
            first_seen_at=posting.retrieved_at,
            last_seen_at=posting.retrieved_at,
            last_checked_at=posting.retrieved_at,
        )
    )
    # The attribution FK targets this row. Flush before the attribution is inserted.
    session.flush()
    return posting.id


def _save_seen(
    session: Session,
    board: SourceBoard,
    run: IngestionRun,
    item: CollectedPosting,
    existing: OpportunitySourceRow | None,
    url_key: str,
    match_key: str | None,
    shared_url: bool,
    shared_match: bool,
    retain_until: datetime | None,
) -> UUID:
    posting = item.opportunity
    payload = raw_json(item.raw_record)
    opportunity_id = (
        existing.opportunity_id
        if existing
        else _assign_opportunity(
            session,
            board,
            posting,
            None if shared_url else url_key,
            None if shared_match else match_key,
        )
    )
    payload_changed = existing is None or existing.raw_record != payload
    values = {
        "source_url": str(posting.source_url),
        "application_url": str(posting.application_url),
        "url_key": url_key,
        "match_key": match_key,
        "normalized": posting.model_dump(mode="json"),
        "retain_until": retain_until,
        "raw_record": payload,
        "last_seen_at": posting.retrieved_at,
        "last_checked_at": posting.retrieved_at,
        "available": True,
        "misses": 0,
    }
    statement = (
        insert(OpportunitySourceRow)
        .values(
            board_id=board.id,
            external_id=posting.external_id,
            opportunity_id=opportunity_id,
            first_seen_at=posting.retrieved_at,
            **values,
        )
        .on_conflict_do_update(
            index_elements=[
                OpportunitySourceRow.board_id,
                OpportunitySourceRow.external_id,
            ],
            set_=values,
        )
        .returning(OpportunitySourceRow.id)
    )
    source_id = session.scalars(statement).one()
    session.add(
        OpportunityCheck(
            opportunity_source_id=source_id,
            run_id=run.id,
            outcome="seen",
            checked_at=posting.retrieved_at,
            raw_record=payload if payload_changed else None,
        )
    )
    return opportunity_id


def _refresh_canonical(session: Session, ids: set[UUID]) -> None:
    if not ids:
        return
    # Some rows were upserted directly. Reload them instead of using ORM state
    # previously loaded to look up the board's exact identities.
    session.flush()
    attributions = session.scalars(
        select(OpportunitySourceRow)
        .where(OpportunitySourceRow.opportunity_id.in_(ids))
        .execution_options(populate_existing=True)
    )
    groups = defaultdict(list)
    for attribution in attributions:
        groups[attribution.opportunity_id].append(attribution)
    for row in session.scalars(
        select(OpportunityRow).where(OpportunityRow.id.in_(ids))
    ):
        sources = groups[row.id]
        active = [source for source in sources if source.available]
        preferred = min(
            active or sources, key=lambda source: (source.misses, source.id)
        )
        current = Opportunity.model_validate(preferred.normalized)
        row.title = current.title
        row.location = current.location
        row.country = current.country
        row.employment_type = current.employment_type
        row.career_stage = current.career_stage
        row.fresher_eligible = current.fresher_eligible
        row.canonical_application_url = preferred.application_url
        row.canonical_source_url = preferred.source_url
        row.status = "active" if active else "unavailable"
        row.india_locations = sorted(
            {
                region
                for source in active or sources
                for region in source.normalized["india_locations"]
            }
        )
        row.first_seen_at = min(source.first_seen_at for source in sources)
        row.last_seen_at = max(source.last_seen_at for source in sources)
        row.last_checked_at = max(source.last_checked_at for source in sources)


def _apply_snapshot(
    session: Session,
    board: SourceBoard,
    run: IngestionRun,
    snapshot: BoardSnapshot,
    retain_until: datetime | None = None,
    local_index: bool = True,
) -> None:
    tracked = {
        row.external_id: row
        for row in session.scalars(
            select(OpportunitySourceRow).where(
                OpportunitySourceRow.board_id == board.id
            )
        )
    }
    url_keys = [
        application_url_key(str(item.opportunity.application_url))
        for item in snapshot.postings
    ]
    match_keys = [
        cross_source_key(item.opportunity) if local_index else None
        for item in snapshot.postings
    ]
    url_counts = Counter(url_keys)
    match_counts = Counter(match_keys)
    affected: set[UUID] = set()
    seen = set()

    for item, url_key, match_key in zip(
        snapshot.postings, url_keys, match_keys, strict=True
    ):
        external_id = item.opportunity.external_id
        existing = tracked.get(external_id)
        if run.mode == "revalidate" and existing is None:
            continue
        affected.add(
            _save_seen(
                session,
                board,
                run,
                item,
                existing,
                url_key,
                match_key,
                url_counts[url_key] > 1,
                match_counts[match_key] > 1,
                retain_until,
            )
        )
        seen.add(external_id)
    run.seen_count = len(seen)

    if snapshot.report.status == "ok":
        for external_id in tracked.keys() - seen:
            attribution = tracked[external_id]
            checked_at = snapshot.report.retrieved_at
            attribution.last_checked_at = checked_at
            attribution.misses = min(attribution.misses + 1, _MISSES_TO_CLOSE)
            attribution.available = attribution.misses < _MISSES_TO_CLOSE
            session.add(
                OpportunityCheck(
                    opportunity_source_id=attribution.id,
                    run_id=run.id,
                    checked_at=checked_at,
                    outcome="missing" if attribution.available else "unavailable",
                )
            )
            run.missing_count += 1
            affected.add(attribution.opportunity_id)

    _refresh_canonical(session, affected)


def _run_result(session: Session, run: IngestionRun, board: SourceBoard) -> RunResult:
    errors = tuple(
        session.scalars(
            select(IngestionError.message)
            .where(IngestionError.run_id == run.id)
            .order_by(IngestionError.id)
        )
    )
    return RunResult(
        run.id,
        board.key,
        run.status,
        run.raw_count,
        run.seen_count,
        run.missing_count,
        errors,
    )


def finish_run(engine: Engine, run_id: int, snapshot: BoardSnapshot) -> RunResult:
    """Commit one observation atomically. Replaying a committed run is a no-op."""
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        run = session.get_one(IngestionRun, run_id)
        board = session.get_one(SourceBoard, run.board_id)
        if snapshot.report.board.key.casefold() != board.key:
            raise ValueError(f"Snapshot board does not match run {run_id}.")
        if run.status != "running":
            return _run_result(session, run, board)

        report = snapshot.report
        run.api_url = str(report.api_url)
        run.raw_count = report.raw_count
        run.finished_at = datetime.now(UTC)
        newer = session.scalar(
            select(
                exists().where(
                    IngestionRun.board_id == board.id,
                    IngestionRun.id > run_id,
                    IngestionRun.status.in_(("ok", "partial", "failed")),
                )
            )
        )
        if newer:
            run.status = "superseded"
            return _run_result(session, run, board)

        allowed, policy = grant_for(session, board.id, run.finished_at)
        if not allowed:
            run.status = "superseded"
            return _run_result(session, run, board)
        if policy:
            permission_updated = session.scalar(
                select(SourcePermission.updated_at)
                .join(
                    SourceCandidate,
                    SourceCandidate.key == SourcePermission.candidate_key,
                )
                .where(SourceCandidate.board_id == board.id)
            )
            if permission_updated and permission_updated > run.started_at:
                run.status = "superseded"
                return _run_result(session, run, board)
        run.status = report.status
        for issue in snapshot.issues:
            session.add(
                IngestionError(
                    run_id=run.id,
                    occurred_at=report.retrieved_at,
                    kind=issue.kind,
                    message=issue.message,
                    raw_record=raw_json(issue.raw_record)
                    if issue.kind == "record" and not policy
                    else None,
                )
            )
        if report.error:
            session.add(
                IngestionError(
                    run_id=run.id,
                    occurred_at=report.retrieved_at,
                    kind="fetch",
                    message=report.error,
                )
            )
        if report.status != "failed":
            if policy:
                snapshot = replace(
                    snapshot,
                    postings=tuple(
                        CollectedPosting(redact(item.opportunity, policy), None)
                        for item in snapshot.postings
                    ),
                )
            _apply_snapshot(
                session,
                board,
                run,
                snapshot,
                expiry(policy, report.retrieved_at) if policy else None,
                not policy or policy.local_index,
            )
        return _run_result(session, run, board)


def _fail_run(engine: Engine, run_id: int, message: str, kind: str) -> RunResult:
    with Session(engine) as session, session.begin():
        lock_writes(session.connection())
        run = session.get_one(IngestionRun, run_id)
        board = session.get_one(SourceBoard, run.board_id)
        if run.status == "running":
            run.status = "failed"
            run.finished_at = datetime.now(UTC)
            session.add(
                IngestionError(
                    run_id=run_id,
                    occurred_at=run.finished_at,
                    kind=kind,
                    message=message,
                )
            )
        return _run_result(session, run, board)


async def ingest(
    engine: Engine,
    boards: tuple[Board, ...],
    http: JsonHttpClient,
    mode: Mode,
) -> list[RunResult]:
    runs = begin_runs(engine, boards, mode)
    if not runs:
        return []
    with Session(engine) as session:
        configured = {
            run_id: (board_id, Board.model_validate(configuration))
            for run_id, board_id, configuration in session.execute(
                select(IngestionRun.id, SourceBoard.id, SourceBoard.configuration)
                .join(SourceBoard, SourceBoard.id == IngestionRun.board_id)
                .where(IngestionRun.id.in_(runs))
            )
        }
        approved = []
        projections = {}
        requested_runs = []
        for run_id in runs:
            board_id, board = configured[run_id]
            allowed, policy = grant_for(session, board_id, datetime.now(UTC))
            if allowed:
                requested_runs.append(run_id)
                approved.append(board)
                if policy:
                    projections[board.key] = partial(project_posting, permission=policy)
    blocked = [
        _fail_run(
            engine,
            run_id,
            "Source authorization changed before collection.",
            "permission",
        )
        for run_id in runs
        if run_id not in requested_runs
    ]
    runs = requested_runs
    try:
        snapshots = await collect_boards(tuple(approved), http, projections=projections)
    except Exception as exc:
        for run_id in runs:
            _fail_run(
                engine,
                run_id,
                f"Unexpected collection error ({type(exc).__name__})",
                "collection",
            )
        raise

    results = blocked
    for run_id, snapshot in zip(runs, snapshots, strict=True):
        try:
            result = finish_run(engine, run_id, snapshot)
        except (SQLAlchemyError, ValueError) as exc:
            # The board transaction has rolled back. Record the failure independently.
            detail = getattr(getattr(exc, "orig", None), "sqlstate", None)
            message = f"Storing snapshot failed ({type(exc).__name__}"
            message += f", SQLSTATE {detail})" if detail else ")"
            result = _fail_run(engine, run_id, message, "storage")
        results.append(result)
    return results
