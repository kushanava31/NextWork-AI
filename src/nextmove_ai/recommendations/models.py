"""Typed inputs and reproducible ranking explanations."""

from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

from nextmove_ai.discovery.models import (
    Compensation,
    EmploymentType,
    IndiaLocation,
    Location,
    WorkMode,
)
from nextmove_ai.profile.models import CareerPreferences, CountryCode, Education
from nextmove_ai.profile.vocabulary import skill_key
from nextmove_ai.trust.models import Attribution, Finding


class Method(StrEnum):
    KEYWORD = "keyword"
    TFIDF = "tfidf"
    HYBRID = "hybrid"
    SEMANTIC = "semantic"
    EVIDENCE = "evidence"


class CheckState(StrEnum):
    MET = "met"
    UNMET = "unmet"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class EligibilityState(StrEnum):
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"
    UNKNOWN = "unknown"


class ProjectEvidence(BaseModel):
    skill: str
    project: str
    excerpt: str
    source_url: HttpUrl | None = None
    document_id: UUID | None = None
    page: int | None = None
    line: int | None = None

    @field_validator("skill")
    @classmethod
    def normalize_skill(cls, value: str) -> str:
        return skill_key(value)


class Candidate(BaseModel):
    """Evidence aligned with a reviewed profile, without contact details."""

    verified_skills: frozenset[str] = frozenset()
    reported_skills: frozenset[str] = frozenset()
    projects: tuple[ProjectEvidence, ...] = ()
    education: tuple[Education, ...] = ()
    reviewed_certifications: tuple[str, ...] = ()
    work_authorized_countries: tuple[CountryCode, ...] | None = None
    professional_experience_years: float | None = Field(default=None, ge=0, le=80)
    preferences: CareerPreferences = Field(default_factory=CareerPreferences)

    @field_validator("verified_skills", "reported_skills")
    @classmethod
    def normalize_skills(cls, values: frozenset[str]) -> frozenset[str]:
        return frozenset(skill_key(value) for value in values)


class Listing(BaseModel):
    """Canonical live catalogue fields used by the ranker."""

    id: UUID
    title: str
    company: str
    description: str | None = None
    location: str | None = None
    locations: tuple[Location, ...] = ()
    country: str | None = None
    india_locations: tuple[IndiaLocation, ...] = ()
    employment_type: EmploymentType = EmploymentType.UNKNOWN
    work_mode: WorkMode = WorkMode.UNKNOWN
    required_experience: str | None = None
    eligibility_requirements: tuple[str, ...] = ()
    compensation: tuple[Compensation, ...] = ()
    application_url: HttpUrl | None = None
    source_url: HttpUrl | None = None
    stale: bool | None = None
    last_seen_at: AwareDatetime | None = None
    last_checked_at: AwareDatetime | None = None
    sources: tuple[Attribution, ...] = ()


class Weights(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    required_skill_coverage: float = Field(default=0.35, ge=0, le=1)
    semantic_similarity: float = Field(default=0.25, ge=0, le=1)
    project_evidence_relevance: float = Field(default=0.15, ge=0, le=1)
    career_preference_alignment: float = Field(default=0.15, ge=0, le=1)
    opportunity_quality: float = Field(default=0.10, ge=0, le=1)

    @model_validator(mode="after")
    def check_sum(self) -> Self:
        if not abs(sum(self.model_dump().values()) - 1) < 1e-8:
            raise ValueError("Ranking weights must sum to one.")
        return self


class EligibilityCheck(BaseModel):
    constraint: str
    state: CheckState
    explanation: str


class ScoreFactor(BaseModel):
    factor: str
    value: float = Field(ge=0, le=1)
    weight: float = Field(ge=0, le=1)
    contribution: float = Field(ge=0, le=1)
    explanation: str


class Recommendation(BaseModel):
    opportunity_id: UUID
    title: str
    company: str
    application_url: HttpUrl | None
    source_url: HttpUrl | None
    eligibility: EligibilityState
    constraints: tuple[EligibilityCheck, ...]
    unknown_requirements: tuple[str, ...]
    matching_skills: tuple[str, ...]
    missing_skills: tuple[str, ...]
    matching_preferred_skills: tuple[str, ...] = ()
    preferred_skills: tuple[str, ...] = ()
    unverified_matching_skills: tuple[str, ...]
    project_evidence: tuple[ProjectEvidence, ...]
    factors: tuple[ScoreFactor, ...]
    quality_evidence: tuple[Finding, ...] = ()
    relevance_score: float = Field(ge=0, le=100)


class ExcludedListing(BaseModel):
    opportunity_id: UUID
    title: str
    eligibility: EligibilityState
    constraints: tuple[EligibilityCheck, ...]


class RecommendationBatch(BaseModel):
    method: Method
    results: tuple[Recommendation, ...]
    excluded: tuple[ExcludedListing, ...]
