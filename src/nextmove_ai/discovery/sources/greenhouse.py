"""Greenhouse Job Board API adapter."""

from collections.abc import AsyncIterator
from decimal import Decimal

import httpx
from pydantic import AwareDatetime, BaseModel, HttpUrl, StrictInt

from ..models import Board, Compensation, Location, NonEmpty, SourcePosting
from ..text import plain_text
from .base import OpportunitySource, SourceError, rows_from


class _Location(BaseModel):
    name: str | None = None


class _Metadata(BaseModel):
    name: str
    value: object = None


class _Job(BaseModel):
    id: StrictInt
    title: NonEmpty
    absolute_url: HttpUrl
    location: _Location | None = None
    content: str | None = None
    first_published: AwareDatetime | None = None
    metadata: list[_Metadata] | None = None


class _PayRange(BaseModel):
    min_cents: StrictInt | None = None
    max_cents: StrictInt | None = None
    currency_type: str | None = None
    blurb: str | None = None


def _metadata_text(job: _Job, labels: set[str]) -> str | None:
    for item in job.metadata or []:
        if item.name.strip().casefold() in labels and isinstance(item.value, str):
            if value := item.value.strip():
                return value
    return None


class GreenhouseSource(OpportunitySource):
    def endpoint(self, board: Board) -> httpx.URL:
        return httpx.URL(
            f"https://boards-api.greenhouse.io/v1/boards/{board.slug}/jobs",
            params={"content": "true"},
        )

    async def pages(self, board: Board) -> AsyncIterator[list[object]]:
        url = self.endpoint(board)
        payload = await self.http.get(url)
        rows = rows_from(payload, url, "jobs")
        yield rows

        # A count mismatch can signal an incomplete upstream snapshot.
        meta = payload.get("meta") if isinstance(payload, dict) else None
        if isinstance(meta, dict) and isinstance(meta.get("total"), int):
            if meta["total"] != len(rows):
                raise SourceError(
                    f"Greenhouse reported {meta['total']} jobs, received {len(rows)}"
                )

    def parse(self, row: object, board: Board) -> SourcePosting:
        job = _Job.model_validate(row)
        name = job.location.name if job.location else None
        return SourcePosting(
            external_id=str(job.id),
            title=job.title,
            description=plain_text(job.content),
            locations=(Location(name=name),) if name and name.strip() else (),
            employment=_metadata_text(
                job, {"employment type", "job type", "commitment"}
            ),
            workplace=_metadata_text(
                job, {"workplace type", "work mode", "location type"}
            ),
            source_url=job.absolute_url,
            application_url=job.absolute_url,
            published_at=job.first_published,
        )

    async def enrich(self, posting: SourcePosting, board: Board) -> SourcePosting:
        if not board.greenhouse_pay_transparency:
            return posting

        url = self.endpoint(board).copy_with(
            path=f"{self.endpoint(board).path}/{posting.external_id}",
            params={"pay_transparency": "true"},
        )
        detail = await self.http.get(url)
        pay_ranges = _Detail.model_validate(detail).pay_input_ranges or []
        compensation = tuple(
            Compensation(
                minimum=Decimal(item.min_cents).scaleb(-2)
                if item.min_cents is not None
                else None,
                maximum=Decimal(item.max_cents).scaleb(-2)
                if item.max_cents is not None
                else None,
                currency=item.currency_type,
                description=plain_text(item.blurb),
            )
            for item in pay_ranges
        )
        return posting.model_copy(update={"compensation": compensation})


class _Detail(BaseModel):
    pay_input_ranges: list[_PayRange] | None = None
