"""Ashby public Job Postings API adapter."""

from collections.abc import AsyncIterator
from decimal import Decimal

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, HttpUrl, StrictBool
from pydantic.alias_generators import to_camel

from ..models import Board, Compensation, Location, NonEmpty, SourcePosting
from ..text import plain_text
from .base import OpportunitySource, SourceError, rows_from


class _AshbyModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel)


class _PostalAddress(_AshbyModel):
    address_locality: str | None = None
    address_region: str | None = None
    address_country: str | None = None


class _Address(_AshbyModel):
    postal_address: _PostalAddress | None = None


class _SecondaryLocation(_AshbyModel):
    location: str | None = None
    address: _PostalAddress | None = None


class _Component(_AshbyModel):
    compensation_type: str | None = None
    min_value: Decimal | None = None
    max_value: Decimal | None = None
    currency_code: str | None = None
    interval: str | None = None
    summary: str | None = None


class _Tier(_AshbyModel):
    components: list[_Component] | None = None


class _Compensation(_AshbyModel):
    compensation_tiers: list[_Tier] | None = None
    summary_components: list[_Component] | None = None


class _Job(_AshbyModel):
    id: NonEmpty | None = None
    title: NonEmpty
    job_url: HttpUrl
    apply_url: HttpUrl | None = None
    location: str | None = None
    address: _Address | None = None
    secondary_locations: list[_SecondaryLocation] | None = None
    description_plain: str | None = None
    description_html: str | None = None
    employment_type: str | None = None
    workplace_type: str | None = None
    is_remote: StrictBool | None = None
    is_listed: StrictBool | None = None
    published_at: AwareDatetime | None = None
    compensation: _Compensation | None = None
    should_display_compensation_on_job_postings: StrictBool | None = None


def _location(name: str | None, address: _PostalAddress | None) -> Location | None:
    name = (name or "").strip()
    country = address.address_country if address else None
    if not name and address:
        name = ", ".join(
            part
            for part in (address.address_locality, address.address_region, country)
            if part and part.strip()
        )
    return Location(name=name, country=country) if name else None


def _pay(job: _Job) -> tuple[Compensation, ...]:
    data = job.compensation
    if data is None or job.should_display_compensation_on_job_postings is False:
        return ()
    components = data.summary_components or [
        item for tier in data.compensation_tiers or [] for item in tier.components or []
    ]
    compensation = [
        Compensation(
            minimum=item.min_value,
            maximum=item.max_value,
            currency=item.currency_code,
            interval=item.interval,
            description=item.summary,
        )
        for item in components
        if (item.compensation_type or "").casefold() in {"salary", "stipend"}
    ]
    return tuple(
        item
        for index, item in enumerate(compensation)
        if item not in compensation[:index]
    )


class AshbySource(OpportunitySource):
    def endpoint(self, board: Board) -> httpx.URL:
        return httpx.URL(
            f"https://api.ashbyhq.com/posting-api/job-board/{board.slug}",
            params={"includeCompensation": "true"},
        )

    async def pages(self, board: Board) -> AsyncIterator[list[object]]:
        url = self.endpoint(board)
        yield rows_from(await self.http.get(url), url, "jobs")

    def parse(self, row: object, board: Board) -> SourcePosting | None:
        if isinstance(row, dict) and row.get("isListed") is False:
            return None

        job = _Job.model_validate(row)
        external_id = job.id
        if external_id is None:
            # The documented payload may omit id. Its hosted job URL identifies the posting.
            segments = (job.job_url.path or "").strip("/").split("/")
            if (
                job.job_url.host != "jobs.ashbyhq.com"
                or len(segments) != 2
                or segments[0] != board.slug
            ):
                raise SourceError(
                    "Ashby posting has neither an id nor a board-specific hosted job URL"
                )
            external_id = segments[1]

        locations = [
            _location(job.location, job.address.postal_address if job.address else None)
        ]
        locations.extend(
            _location(item.location, item.address)
            for item in job.secondary_locations or []
        )
        workplace = job.workplace_type
        if (not workplace or workplace.casefold() == "unspecified") and job.is_remote:
            workplace = "remote"

        return SourcePosting(
            external_id=external_id,
            title=job.title,
            description=job.description_plain or plain_text(job.description_html),
            locations=tuple(location for location in locations if location is not None),
            employment=job.employment_type,
            workplace=workplace,
            compensation=_pay(job),
            source_url=job.job_url,
            application_url=job.apply_url or job.job_url,
            published_at=job.published_at,
        )
