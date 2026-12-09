"""Stable, serializable check results and their source observations."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from nextmove_ai.discovery.models import Compensation, EmploymentType


class Category(StrEnum):
    TRUST = "trust"
    QUALITY = "quality"


class Result(StrEnum):
    CONFIRMED = "evidence_confirmed"
    WARNING = "warning_detected"
    UNAVAILABLE = "information_unavailable"
    REVIEW = "further_verification_needed"


class Severity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Strength(StrEnum):
    NONE = "none"
    LIMITED = "limited"
    MODERATE = "moderate"
    STRONG = "strong"


class Source(BaseModel):
    kind: str
    url: str | None = None


class Finding(BaseModel):
    check_id: str
    category: Category
    evidence: tuple[str, ...]
    source: Source
    severity: Severity
    strength: Strength
    timestamp: AwareDatetime
    result: Result
    explanation: str
    applicable: bool = True


class Attribution(BaseModel):
    provider: str
    board: str
    external_id: str
    source_url: str | None = None
    board_url: str | None = None
    api_url: str | None = None
    available: bool | None = None
    consecutive_misses: int | None = None
    last_seen_at: AwareDatetime | None = None
    last_checked_at: AwareDatetime | None = None


class TrustInput(BaseModel):
    """Only public listing content and source metadata enter this engine."""

    id: UUID
    title: str
    company: str = ""
    description: str | None = None
    location: str | None = None
    employment_type: EmploymentType = EmploymentType.UNKNOWN
    compensation: tuple[Compensation, ...] = ()
    eligibility_requirements: tuple[str, ...] = ()
    source_url: str | None = None
    application_url: str | None = None
    status: Literal["active", "unavailable"] | None = None
    stale: bool | None = None
    last_seen_at: AwareDatetime | None = None
    last_checked_at: AwareDatetime | None = None
    sources: tuple[Attribution, ...] = ()
    application_deadline: AwareDatetime | None = None


class EmployerReference(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    board_url: str
    website: str
    careers_url: str
    link_evidence_url: str | None = None
    employer_names: tuple[str, ...] = ()
    recorded_career_link: bool = False


class TrustPolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    stale_after_days: int = Field(default=7, gt=0)
    exceptional_monthly_inr: int = Field(default=250_000, gt=0)


class Assessment(BaseModel):
    opportunity_id: UUID
    rule_version: str
    checked_at: datetime
    trust: tuple[Finding, ...]
    quality: tuple[Finding, ...]
    quality_score: float = Field(ge=0, le=1)
