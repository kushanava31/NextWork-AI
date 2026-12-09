"""Lever Postings API adapter, including its offset pagination."""

from collections.abc import AsyncIterator
from decimal import Decimal

import httpx
from pydantic import BaseModel, ConfigDict, HttpUrl, StrictInt
from pydantic.alias_generators import to_camel

from ..models import Board, Compensation, Location, NonEmpty, SourcePosting
from ..text import plain_text
from .base import OpportunitySource, SourceError, rows_from


class _LeverModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel)


class _Categories(_LeverModel):
    location: str | None = None
    all_locations: list[str] | None = None
    commitment: str | None = None


class _Salary(BaseModel):
    min: Decimal | None = None
    max: Decimal | None = None
    currency: str | None = None
    interval: str | None = None


class _Section(BaseModel):
    text: str | None = None
    content: str | None = None


class _Job(_LeverModel):
    id: NonEmpty
    text: NonEmpty
    hosted_url: HttpUrl
    apply_url: HttpUrl | None = None
    categories: _Categories | None = None
    country: str | None = None
    workplace_type: str | None = None
    description: str | None = None
    description_plain: str | None = None
    additional_plain: str | None = None
    lists: list[_Section] | None = None
    salary_range: _Salary | None = None
    salary_description_plain: str | None = None
    created_at: StrictInt | None = None


class LeverSource(OpportunitySource):
    page_size = 100
    max_pages = 30

    def endpoint(self, board: Board) -> httpx.URL:
        host = "api.eu.lever.co" if board.lever_eu else "api.lever.co"
        return httpx.URL(
            f"https://{host}/v0/postings/{board.slug}",
            params={"mode": "json", "skip": 0, "limit": self.page_size},
        )

    async def pages(self, board: Board) -> AsyncIterator[list[object]]:
        root = self.endpoint(board)
        for page in range(self.max_pages):
            url = root.copy_merge_params({"skip": page * self.page_size})
            rows = rows_from(await self.http.get(url), url)
            yield rows
            if len(rows) < self.page_size:
                return

        raise SourceError(f"Lever pagination limit reached for {root}")

    def parse(self, row: object, board: Board) -> SourcePosting:
        job = _Job.model_validate(row)
        categories = job.categories or _Categories()
        primary = categories.location
        locations = []
        if primary and primary.strip():
            locations.append(Location(name=primary, country=job.country))
        for location in categories.all_locations or []:
            if location.strip() and location != primary:
                locations.append(Location(name=location))
        if not locations and job.country:
            locations.append(Location(name=job.country, country=job.country))

        description = [job.description_plain or plain_text(job.description)]
        eligibility = []
        for section in job.lists or []:
            if content := plain_text(section.content):
                heading = section.text or ""
                description.append(
                    "\n".join(part for part in (heading, content) if part)
                )
                if heading.strip().casefold() in {
                    "requirements",
                    "eligibility",
                    "qualifications",
                    "minimum qualifications",
                    "required qualifications",
                    "basic qualifications",
                }:
                    eligibility.extend(content.splitlines())
        description.append(job.additional_plain)

        compensation = ()
        pay = job.salary_range or _Salary()
        if job.salary_range or job.salary_description_plain:
            compensation = (
                Compensation(
                    minimum=pay.min,
                    maximum=pay.max,
                    currency=pay.currency,
                    interval=pay.interval,
                    description=job.salary_description_plain,
                ),
            )

        # Lever's createdAt describes record creation, not first publication.
        return SourcePosting(
            external_id=job.id,
            title=job.text,
            description="\n".join(part for part in description if part) or None,
            locations=tuple(locations),
            employment=categories.commitment,
            workplace=job.workplace_type,
            compensation=compensation,
            eligibility=tuple(eligibility),
            source_url=job.hosted_url,
            application_url=job.apply_url or job.hosted_url,
        )
