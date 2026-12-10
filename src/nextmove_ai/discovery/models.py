"""Validated data exchanged between the adapters and the discovery application."""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
)

from .categories import Category, ListingRequirements

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")]


class Provider(StrEnum):
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ASHBY = "ashby"


class EmploymentType(StrEnum):
    INTERNSHIP = "internship"
    FULL_TIME = "full-time"
    PART_TIME = "part-time"
    CONTRACT = "contract"
    TEMPORARY = "temporary"
    APPRENTICESHIP = "apprenticeship"
    UNKNOWN = "unknown"


class WorkMode(StrEnum):
    ON_SITE = "on-site"
    HYBRID = "hybrid"
    REMOTE = "remote"
    UNKNOWN = "unknown"


class CareerStage(StrEnum):
    INTERNSHIP = "internship"
    ENTRY_LEVEL = "entry-level"
    EXPERIENCED = "experienced"
    UNKNOWN = "unknown"


class IndiaLocation(StrEnum):
    BENGALURU = "bengaluru"
    HYDERABAD = "hyderabad"
    PUNE = "pune"
    MUMBAI = "mumbai"
    DELHI_NCR = "delhi-ncr"
    CHENNAI = "chennai"
    KOLKATA = "kolkata"
    AHMEDABAD = "ahmedabad"
    OTHER_INDIA = "other-india"
    REMOTE_INDIA = "remote-india"


class Board(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    key: Slug
    company: NonEmpty
    company_key: Slug | None = None
    provider: Provider
    slug: Slug
    board_url: HttpUrl
    lever_eu: bool = False
    greenhouse_pay_transparency: bool = False


class Location(BaseModel):
    name: NonEmpty
    country: str | None = None


class Compensation(BaseModel):
    """Employer-provided numbers in the original currency and pay period."""

    minimum: Decimal | None = None
    maximum: Decimal | None = None
    currency: str | None = None
    interval: str | None = None
    description: str | None = None


class SourcePosting(BaseModel):
    """Provider-neutral representation of the fields returned by an adapter."""

    external_id: NonEmpty
    title: NonEmpty
    description: str | None = None
    locations: tuple[Location, ...] = ()
    employment: str | None = None
    workplace: str | None = None
    compensation: tuple[Compensation, ...] = ()
    eligibility: tuple[str, ...] = ()
    source_url: HttpUrl
    application_url: HttpUrl
    published_at: AwareDatetime | None = None


class Opportunity(BaseModel):
    id: UUID
    external_id: NonEmpty
    title: NonEmpty
    company: NonEmpty
    description: str | None
    location: str | None
    locations: tuple[Location, ...]
    country: str | None
    employment_type: EmploymentType
    work_mode: WorkMode
    compensation: tuple[Compensation, ...] = ()
    required_experience: str | None
    eligibility_requirements: tuple[str, ...] = ()
    application_url: HttpUrl
    provider: Provider
    board_key: Slug
    board_url: HttpUrl
    source_url: HttpUrl
    api_url: HttpUrl
    published_at: AwareDatetime | None
    retrieved_at: AwareDatetime
    listing_status: Literal["published"] = "published"
    india_locations: tuple[IndiaLocation, ...] = ()
    remote_india_evidence: str | None = None
    career_stage: CareerStage
    fresher_eligible: bool | None = None
    classification_evidence: tuple[str, ...] = ()
    category: Category | None = None
    structured_requirements: ListingRequirements = Field(
        default_factory=ListingRequirements
    )


class Counts(BaseModel):
    total: int
    india: int
    internships: int
    freshers: int
    entry_level: int
    india_internships: int
    india_freshers: int
    india_entry_level: int


class SourceReport(BaseModel):
    board: Board
    api_url: HttpUrl
    retrieved_at: AwareDatetime
    raw_count: int
    counts: Counts
    skipped_unlisted: int
    issues: tuple[str, ...]
    error: str | None
    status: Literal["ok", "partial", "failed"]


class DiscoveryReport(BaseModel):
    counts: Counts
    sources: tuple[SourceReport, ...]
    matched: int
    results: list[Opportunity] = Field(default_factory=list)
