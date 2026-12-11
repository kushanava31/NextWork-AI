"""Typed public evidence, market statistics, and capability gaps."""

from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints

from nextmove_ai.discovery.models import EmploymentType, IndiaLocation, Provider

QueryText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)
]


class RetrievalMethod(StrEnum):
    KEYWORD = "keyword"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    india_only: bool = True
    location: IndiaLocation | None = None
    employment_type: EmploymentType | None = None
    provider: Provider | None = None
    company: str | None = None
    opportunity_ids: tuple[UUID, ...] | None = None


class Passage(BaseModel):
    opportunity_id: UUID
    ordinal: int
    title: str
    company: str
    heading: str
    excerpt: str
    start: int
    end: int
    source_url: str
    provider: str
    board: str
    observed_at: AwareDatetime
    score: float


class Retrieval(BaseModel):
    method: RetrievalMethod
    passages: tuple[Passage, ...]
    indexed_opportunities: int
    embedded_opportunities: int
    available_opportunities: int


class Citation(BaseModel):
    opportunity_id: UUID
    title: str
    company: str
    source_url: str
    provider: str
    board: str
    observed_at: AwareDatetime
    excerpt: str


class Demand(BaseModel):
    skill: str
    postings: int
    share: float
    evidence: tuple[Citation, ...]


class Combination(BaseModel):
    skills: tuple[str, str]
    postings: int


class ExperienceBand(BaseModel):
    minimum_years: float
    postings: int


class Coverage(BaseModel):
    provider: str
    board: str
    postings: int


class DistributionBucket(BaseModel):
    label: str
    postings: int


class MarketField(BaseModel):
    field: str
    known: int
    missing_share: float | None
    buckets: tuple[DistributionBucket, ...]


class SkillShareChange(BaseModel):
    skill: str
    previous_month: str
    latest_month: str
    previous_postings: int
    latest_postings: int
    previous_share: float
    latest_share: float
    change_percentage_points: float


class MarketReport(BaseModel):
    role: str
    cohort_rule: str
    sample_size: int
    target_sample_size: int
    sufficient_for_summary: bool
    coverage: tuple[Coverage, ...]
    observed_from: AwareDatetime | None
    observed_to: AwareDatetime | None
    earliest_publication: AwareDatetime | None
    latest_publication: AwareDatetime | None
    publication_dates_known: int
    required_skills: tuple[Demand, ...]
    preferred_skills: tuple[Demand, ...]
    experience: tuple[ExperienceBand, ...]
    experience_unknown: int
    technology_combinations: tuple[Combination, ...]
    distributions: tuple[MarketField, ...] = ()
    observed_skill_changes: tuple[SkillShareChange, ...] = ()
    sample: tuple[Citation, ...]
    limitations: tuple[str, ...]


class GapState(StrEnum):
    SUPPORTED = "supported"
    INSUFFICIENT = "insufficient_evidence"
    MISSING = "missing_from_profile"


class SkillGap(BaseModel):
    skill: str
    state: GapState
    required_postings: int
    preferred_postings: int
    observations: tuple[str, ...]


class ProjectMilestone(BaseModel):
    step: str
    demonstration: str


class ProjectRecommendation(BaseModel):
    project_key: UUID
    target_role: str
    prerequisites: tuple[str, ...] = ()
    evaluation_criteria: tuple[str, ...] = ()
    title: str
    why: str
    develops: tuple[str, ...]
    addresses: tuple[str, ...]
    motivated_by: tuple[Citation, ...]
    milestones: tuple[ProjectMilestone, ...]
    completion_evidence: str


class GrowthReport(BaseModel):
    channel: str = "deterministic"
    user_id: UUID | None = None
    market: MarketReport
    gaps: tuple[SkillGap, ...] = ()
    projects: tuple[ProjectRecommendation, ...] = ()


class IndexResult(BaseModel):
    opportunities: int
    chunks: int
    embeddings_computed: int
    skipped_changed: int
