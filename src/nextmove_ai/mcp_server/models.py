"""Public payloads for the local MCP interface."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, HttpUrl

from nextmove_ai.applications.models import HistoryEntry
from nextmove_ai.discovery.categories import Category, ListingRequirements
from nextmove_ai.discovery.models import (
    CareerStage,
    Compensation,
    EmploymentType,
    IndiaLocation,
    Location,
    Provider,
    WorkMode,
)
from nextmove_ai.growth.models import GrowthReport, MarketReport, ProjectRecommendation
from nextmove_ai.profile.models import Education, EvidenceKind, ReviewState
from nextmove_ai.recommendations.models import ExcludedListing, Method, Recommendation

Stage = CareerStage | Literal["fresher"]
ListingStatus = Literal["active", "unavailable"]


class ProfessionalBackground(BaseModel):
    location: str | None
    education: tuple[Education, ...]
    work_authorized_countries: tuple[str, ...] | None
    professional_experience_years: float | None


class Preferences(BaseModel):
    target_roles: tuple[str, ...]
    locations: tuple[str, ...]
    work_modes: tuple[str, ...]
    employment_types: tuple[str, ...]
    countries: tuple[str, ...]
    minimum_monthly_stipend_inr: int | None


class EvidenceReference(BaseModel):
    origin: str
    method: str
    page: int | None
    line: int | None
    url: HttpUrl | None
    snapshot_commit: str | None
    attributed_commit: str | None


class SkillEvidence(BaseModel):
    id: UUID
    kind: EvidenceKind
    state: ReviewState
    document_id: UUID | None
    project_id: UUID | None
    provenance: EvidenceReference


class Skill(BaseModel):
    key: str
    name: str
    aliases: tuple[str, ...]
    related: tuple[str, ...]
    evidence: tuple[SkillEvidence, ...]


class Skills(BaseModel):
    skills: tuple[Skill, ...]


class Project(BaseModel):
    id: UUID
    title: str
    repository_url: HttpUrl | None
    document_id: UUID


class Projects(BaseModel):
    projects: tuple[Project, ...]


class ReviewedCredential(BaseModel):
    field: Literal["education", "experience", "certification", "title"]
    value: str
    document_id: UUID
    provenance: EvidenceReference


class CareerProfile(BaseModel):
    information: ProfessionalBackground
    preferences: Preferences
    skills: tuple[Skill, ...]
    projects: tuple[Project, ...]
    reviewed_credentials: tuple[ReviewedCredential, ...]


class ProjectEvidence(BaseModel):
    projects: tuple[Project, ...]
    skills: tuple[Skill, ...]


class OpportunitySummary(BaseModel):
    id: UUID
    company: str
    title: str
    location: str | None
    country: str | None
    india_locations: tuple[IndiaLocation, ...]
    employment_type: EmploymentType
    career_stage: CareerStage
    category: Category | None = None
    structured_requirements: ListingRequirements | None = None
    fresher_eligible: bool | None
    work_mode: WorkMode
    application_url: HttpUrl | None
    source_url: HttpUrl | None
    status: ListingStatus
    stale: bool
    last_seen_at: datetime


class OpportunitySearch(BaseModel):
    opportunities: tuple[OpportunitySummary, ...]


class SourceAttribution(BaseModel):
    provider: Provider
    board: str
    external_id: str
    source_url: HttpUrl
    application_url: HttpUrl | None
    board_url: HttpUrl
    api_url: HttpUrl
    available: bool
    consecutive_misses: int
    first_seen_at: datetime
    last_seen_at: datetime
    last_checked_at: datetime


class OpportunityDetails(OpportunitySummary):
    description: str | None
    locations: tuple[Location, ...]
    compensation: tuple[Compensation, ...]
    required_experience: str | None
    eligibility_requirements: tuple[str, ...]
    published_at: datetime | None
    first_seen_at: datetime
    last_checked_at: datetime
    sources: tuple[SourceAttribution, ...]


class RankingEvidence(BaseModel):
    skill: str
    project: str
    source_url: HttpUrl | None
    document_id: UUID | None
    page: int | None
    line: int | None


class RankedOpportunity(Recommendation):
    project_evidence: tuple[RankingEvidence, ...]


class Ranking(BaseModel):
    method: Method
    results: tuple[RankedOpportunity, ...]
    excluded_count: int
    excluded: tuple[ExcludedListing, ...]


class ProjectRecommendations(BaseModel):
    market: MarketReport
    projects: tuple[ProjectRecommendation, ...]


class LearningPlan(BaseModel):
    status: Literal["ready", "target_role_required"]
    report: GrowthReport | None = None
    message: str | None = None


class ApplicationHistory(BaseModel):
    status: Literal["available"] = "available"
    entries: tuple[HistoryEntry, ...]
