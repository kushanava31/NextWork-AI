"""Operator-entered discovery scope and written permission records."""

from typing import Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    model_validator,
)

from nextmove_ai.discovery.categories import Category
from nextmove_ai.discovery.models import NonEmpty, Slug
from nextmove_ai.trust.urls import parse_https

OptionalField = Literal[
    "description",
    "compensation",
    "eligibility",
    "published_at",
    "programme_schedule",
    "programme_details",
    "application_stages",
]


class EmployerSeed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: Slug = Field(max_length=50)
    employer: NonEmpty = Field(max_length=150)
    official_url: HttpUrl
    career_urls: tuple[HttpUrl, ...] = Field(default=(), max_length=5)
    identity_reference: NonEmpty = Field(max_length=500)
    inspection_reference: NonEmpty = Field(max_length=500)
    board_validation_permitted: bool = False
    seed_origin: Literal[
        "manual",
        "official-site",
        "company-directory",
        "startup-export",
        "search-export",
    ] = "manual"
    reuse_reference: NonEmpty | None = Field(default=None, max_length=500)
    locations: tuple[str, ...] = Field(default=(), max_length=20)
    disciplines: tuple[str, ...] = Field(default=(), max_length=20)
    categories: tuple[Category, ...] = ("job", "internship")

    @model_validator(mode="after")
    def check_domains(self):
        if (
            self.seed_origin in {"company-directory", "startup-export", "search-export"}
            and not self.reuse_reference
        ):
            raise ValueError(
                "Directory and search exports require a written reuse reference."
            )
        domain = parse_https(str(self.official_url)).hostname
        allowed = {
            domain,
            domain.removeprefix("www."),
            f"www.{domain.removeprefix('www.')}",
        }
        if any(
            parse_https(str(url)).hostname not in allowed for url in self.career_urls
        ):
            raise ValueError(
                "Career pages must use the exact official domain or its www alias."
            )
        return self


class ReviewedBoardLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed: EmployerSeed
    page: HttpUrl
    ats_link: HttpUrl


class PermissionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "permission_pending", "authorized", "restricted", "disabled", "revoked"
    ]
    reference: NonEmpty = Field(max_length=600)
    expires_at: AwareDatetime | None = None
    catalogue_display: bool = False
    commercial_display: bool = False
    local_index: bool = False
    fields: frozenset[OptionalField] = frozenset()
    refresh_minutes: int = Field(default=360, ge=15, le=43200)
    retention_days: int = Field(default=7, ge=1, le=365)
    takedown_reference: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def check_grant(self):
        if self.status == "authorized" and (
            not self.catalogue_display
            or not self.expires_at
            or not self.takedown_reference
        ):
            raise ValueError(
                "Authorization requires catalogue display rights, an expiry and a takedown reference."
            )
        if self.local_index and "description" not in self.fields:
            raise ValueError(
                "Local description indexing requires description permission."
            )
        return self


class IngestionObservation(BaseModel):
    id: int
    status: str
    raw_count: int
    seen: int
    started_at: AwareDatetime
    finished_at: AwareDatetime | None


class SourceRecord(BaseModel):
    key: str
    company: str
    domain: str
    provider: str
    slug: str
    career_url: HttpUrl
    discovered_at: AwareDatetime
    verified_at: AwareDatetime | None
    state: str
    allowed: bool
    health: str
    last_successful_ingestion: AwareDatetime | None
    last_failed_or_partial_ingestion: AwareDatetime | None
    evidence: dict[str, object]
    permission: PermissionDecision | None
    ingestion: list[IngestionObservation]


class SourceErrorView(BaseModel):
    run_id: int
    kind: str
    message: str


class SourceCoverage(BaseModel):
    observed_at: AwareDatetime
    scope: str
    candidate_employers: int
    candidate_boards: int
    verified_boards: int
    authorized_boards: int
    tested_boards: int
    rejected_boards: int
    boards_awaiting_authorization: int
    active_ingestion_boards: int
    retrieved_records_7d: int
    unique_listings: int
    active_listings: int
    india_based: int
    india_internships: int
    india_freshers: int
    remote_india: int
    programme_sources: int
    authorized_programme_sources: int
    active_programmes: int
    india_programmes: int
    programmes_by_category: dict[str, int]
    by_city: dict[str, int]
    by_category: dict[str, int]
    by_source: dict[str, int]
    duplicate_rate: float | None
    unavailable_rate: float | None
    listings_with_explicit_deadline: int
    expired_deadline_rate: float | None
    source_failure_rate_7d: float | None
    ingestion_outcomes_7d: dict[str, int]
    recent_source_errors: list[SourceErrorView]
    freshness_days: dict[str, int]
