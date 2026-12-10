"""Collect independent public boards and report verified results and failures."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from pydantic import HttpUrl, ValidationError

from .categories import Category
from .models import (
    Board,
    CareerStage,
    Counts,
    DiscoveryReport,
    IndiaLocation,
    Opportunity,
    Provider,
    SourcePosting,
    SourceReport,
)
from .normalization import normalize
from .sources.ashby import AshbySource
from .sources.base import JsonHttpClient, OpportunitySource, SourceError
from .sources.greenhouse import GreenhouseSource
from .sources.lever import LeverSource


@dataclass(frozen=True)
class DiscoveryQuery:
    india_only: bool = True
    locations: tuple[IndiaLocation, ...] = ()
    stage: str | None = None
    text: str | None = None
    opportunity_id: UUID | None = None
    limit: int = 20
    opportunity_ids: tuple[UUID, ...] | None = None
    offset: int = 0
    min_monthly_stipend_inr: int | None = None
    categories: tuple[Category, ...] = ()

    def matches(self, opportunity: Opportunity) -> bool:
        if self.min_monthly_stipend_inr and not any(
            item.currency == "INR"
            and item.interval in {"month", "monthly"}
            and item.minimum is not None
            and item.minimum >= self.min_monthly_stipend_inr
            for item in opportunity.compensation
        ):
            return False
        if self.categories and opportunity.category not in self.categories:
            return False
        if self.india_only and not opportunity.india_locations:
            return False
        if self.locations and not set(self.locations).intersection(
            opportunity.india_locations
        ):
            return False
        if self.stage == "fresher":
            if opportunity.fresher_eligible is not True:
                return False
        elif self.stage and opportunity.career_stage != self.stage:
            return False
        if (
            self.opportunity_ids is not None
            and opportunity.id not in self.opportunity_ids
        ):
            return False
        if self.opportunity_id and opportunity.id != self.opportunity_id:
            return False
        return (
            not self.text
            or self.text.casefold()
            in f"{opportunity.title} {opportunity.company}".casefold()
        )


@dataclass(frozen=True)
class CollectedPosting:
    opportunity: Opportunity
    raw_record: object


@dataclass(frozen=True)
class CollectionIssue:
    kind: str
    message: str
    raw_record: object = None


@dataclass(frozen=True)
class BoardSnapshot:
    postings: tuple[CollectedPosting, ...]
    report: SourceReport
    issues: tuple[CollectionIssue, ...] = ()


def _counts(opportunities: list[Opportunity]) -> Counts:
    indian = [
        opportunity for opportunity in opportunities if opportunity.india_locations
    ]
    return Counts(
        total=len(opportunities),
        india=len(indian),
        internships=sum(
            item.career_stage == CareerStage.INTERNSHIP for item in opportunities
        ),
        freshers=sum(item.fresher_eligible is True for item in opportunities),
        entry_level=sum(
            item.career_stage == CareerStage.ENTRY_LEVEL for item in opportunities
        ),
        india_internships=sum(
            item.career_stage == CareerStage.INTERNSHIP for item in indian
        ),
        india_freshers=sum(item.fresher_eligible is True for item in indian),
        india_entry_level=sum(
            item.career_stage == CareerStage.ENTRY_LEVEL for item in indian
        ),
    )


def _validation_message(error: ValidationError) -> str:
    fields = [
        ".".join(str(part) for part in entry["loc"]) or "record"
        for entry in error.errors(include_input=False)
    ]
    return f"Invalid fields: {', '.join(fields)}"


async def _collect_board(
    board: Board,
    source: OpportunitySource,
    throttle: asyncio.Semaphore,
    projection: Callable[[SourcePosting], SourcePosting] | None,
) -> BoardSnapshot:
    api_url = HttpUrl(str(source.endpoint(board)))
    postings: list[CollectedPosting] = []
    issues: list[CollectionIssue] = []
    seen_ids: set[str] = set()
    raw_count = 0
    skipped = 0
    pages_received = 0
    error = None

    async with throttle:
        try:
            async for batch in source.pages(board):
                pages_received += 1
                retrieved_at = datetime.now(UTC)
                for row in batch:
                    raw_count += 1
                    try:
                        posting = source.parse(row, board)
                    except ValidationError as exc:
                        issues.append(
                            CollectionIssue(
                                "record",
                                f"Record {raw_count}: {_validation_message(exc)}",
                                row,
                            )
                        )
                        continue
                    except SourceError as exc:
                        issues.append(
                            CollectionIssue("record", f"Record {raw_count}: {exc}", row)
                        )
                        continue
                    if posting is None:
                        skipped += 1
                        continue
                    if posting.external_id in seen_ids:
                        issues.append(
                            CollectionIssue(
                                "record",
                                f"Record {raw_count}: Duplicate source ID {posting.external_id}",
                                row,
                            )
                        )
                        continue

                    seen_ids.add(posting.external_id)
                    try:
                        posting = (
                            projection(posting)
                            if projection
                            else await source.enrich(posting, board)
                        )
                    except ValidationError as exc:
                        issues.append(
                            CollectionIssue(
                                "detail",
                                f"Detail for record {raw_count}: {_validation_message(exc)}",
                            )
                        )
                    except SourceError as exc:
                        issues.append(
                            CollectionIssue(
                                "detail", f"Detail for record {raw_count}: {exc}"
                            )
                        )

                    try:
                        opportunity = normalize(board, posting, api_url, retrieved_at)
                    except ValidationError as exc:
                        issues.append(
                            CollectionIssue(
                                "record",
                                f"Record {raw_count}: {_validation_message(exc)}",
                                row,
                            )
                        )
                        continue
                    postings.append(CollectedPosting(opportunity, row))
        except SourceError as exc:
            error = str(exc)

    status = "ok"
    if error or issues:
        status = (
            "partial"
            if pages_received and (postings or skipped or not raw_count)
            else "failed"
        )
    report = SourceReport(
        board=board,
        api_url=api_url,
        status=status,
        error=error,
        issues=tuple(issue.message for issue in issues),
        raw_count=raw_count,
        skipped_unlisted=skipped,
        counts=_counts([posting.opportunity for posting in postings]),
        retrieved_at=datetime.now(UTC),
    )
    return BoardSnapshot(tuple(postings), report, tuple(issues))


def make_sources(http: JsonHttpClient) -> dict[Provider, OpportunitySource]:
    return {
        Provider.GREENHOUSE: GreenhouseSource(http),
        Provider.LEVER: LeverSource(http),
        Provider.ASHBY: AshbySource(http),
    }


async def collect_boards(
    boards: tuple[Board, ...],
    http: JsonHttpClient,
    *,
    projections: dict[str, Callable[[SourcePosting], SourcePosting]] | None = None,
) -> list[BoardSnapshot]:
    sources = make_sources(http)
    throttle = asyncio.Semaphore(4)
    return await asyncio.gather(
        *(
            _collect_board(
                board,
                sources[board.provider],
                throttle,
                (projections or {}).get(board.key),
            )
            for board in boards
        )
    )


async def discover(
    boards: tuple[Board, ...], http: JsonHttpClient, query: DiscoveryQuery
) -> DiscoveryReport:
    collected = await collect_boards(boards, http)
    opportunities = [
        posting.opportunity for board in collected for posting in board.postings
    ]
    matches = [
        opportunity for opportunity in opportunities if query.matches(opportunity)
    ]
    return DiscoveryReport(
        counts=_counts(opportunities),
        sources=tuple(snapshot.report for snapshot in collected),
        matched=len(matches),
        results=matches[: query.limit] if query.limit else matches,
    )
