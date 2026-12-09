"""Boundary models for user input, extraction, and evidence review."""

import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    ValidationInfo,
    field_validator,
    model_validator,
)

ShortText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00]+$"
    ),
]
LongText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=30_000, pattern=r"^[^\x00]+$"
    ),
]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}$")]
Sha = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
_EMAIL = re.compile(r"[A-Z0-9.!#$%&'*+/=?^_~-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
_PHONE = re.compile(r"\+?[\d(). -]{7,25}")


def validate_contact(field: str, value: str | None) -> str | None:
    if value is not None:
        if field == "email" and not _EMAIL.fullmatch(value):
            raise ValueError("Provide an email address.")
        if field == "phone" and (
            not _PHONE.fullmatch(value) or sum(char.isdecimal() for char in value) < 7
        ):
            raise ValueError("Provide a phone number with at least seven digits.")
    return value


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DocumentKind(StrEnum):
    RESUME = "resume"
    RESEARCH = "research"
    PROJECT = "project"
    GITHUB = "github"


class EvidenceKind(StrEnum):
    SELF_REPORTED = "self_reported"
    PROJECT = "project"
    RESEARCH = "research"
    ASSESSMENT = "assessment"
    UNAVAILABLE = "unavailable"


class ReviewState(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class ReviewDecision(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class FactField(StrEnum):
    NAME = "name"
    EMAIL = "email"
    PHONE = "phone"
    LOCATION = "location"
    EDUCATION = "education"
    EXPERIENCE = "experience"
    CERTIFICATION = "certification"
    TITLE = "title"


class Education(InputModel):
    institution: ShortText
    degree: ShortText | None = None
    discipline: ShortText | None = None
    graduation_year: int | None = Field(default=None, ge=1900, le=2200)
    completed: bool | None = None


class ProfileInfo(InputModel):
    name: ShortText | None = None
    email: ShortText | None = None
    phone: ShortText | None = None
    location: ShortText | None = None
    education: tuple[Education, ...] = Field(default=(), max_length=30)
    work_authorized_countries: tuple[CountryCode, ...] | None = Field(
        default=None, max_length=30
    )
    professional_experience_years: float | None = Field(default=None, ge=0, le=80)

    @field_validator("email", "phone")
    @classmethod
    def check_contact(cls, value: str | None, info: ValidationInfo) -> str | None:
        return validate_contact(info.field_name, value)


class CareerPreferences(InputModel):
    target_roles: tuple[ShortText, ...] = Field(default=(), max_length=30)
    locations: tuple[ShortText, ...] = Field(default=(), max_length=30)
    work_modes: tuple[ShortText, ...] = Field(default=(), max_length=10)
    employment_types: tuple[ShortText, ...] = Field(default=(), max_length=10)
    notes: LongText | None = None
    countries: tuple[CountryCode, ...] = Field(default=(), max_length=30)
    minimum_monthly_stipend_inr: int | None = Field(default=None, ge=0)


class ProjectInput(InputModel):
    title: ShortText
    description: LongText
    contribution_attested: bool = False


class RepositoryRef(InputModel):
    owner: Slug
    repository: Slug


class AssessmentResult(InputModel):
    """Result submitted by a trusted assessment integration."""

    name: ShortText
    issuer: ShortText
    skill: ShortText
    score: int = Field(ge=0)
    maximum: int = Field(gt=0)
    passing_score: int = Field(gt=0)
    artifact_url: HttpUrl
    assessed_at: AwareDatetime

    @model_validator(mode="after")
    def validate_score(self) -> Self:
        if self.score > self.maximum or self.passing_score > self.maximum:
            raise ValueError("Scores must be on the stated assessment scale.")
        return self


class Provenance(InputModel):
    origin: str
    method: str
    quote: str = Field(min_length=1, max_length=1000)
    page: int | None = Field(default=None, ge=1)
    line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    url: HttpUrl | None = None
    path: str | None = None
    snapshot_commit: Sha | None = None
    attributed_commit: Sha | None = None
    attributed_login: str | None = None


class Fact(InputModel):
    id: UUID
    field: FactField
    original_value: ShortText
    provenance: Provenance
    state: ReviewState = ReviewState.PENDING
    corrected_value: ShortText | None = None
    reviewed_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_contact(self) -> Self:
        validate_contact(self.field, self.original_value)
        validate_contact(self.field, self.corrected_value)
        return self


class FactReview(InputModel):
    fact_id: UUID
    decision: ReviewDecision
    corrected_value: ShortText | None = None

    @model_validator(mode="after")
    def correction_requires_acceptance(self) -> Self:
        if self.corrected_value and self.decision != ReviewDecision.ACCEPTED:
            raise ValueError("Accept a fact to save a corrected value.")
        return self


class EvidenceReview(InputModel):
    evidence_id: UUID
    decision: ReviewDecision
    corrected_skill: ShortText | None = None

    @model_validator(mode="after")
    def correction_requires_acceptance(self) -> Self:
        if self.corrected_skill and self.decision != ReviewDecision.ACCEPTED:
            raise ValueError("Accept evidence to correct its skill.")
        return self


class SkillFinding(InputModel):
    skill: str
    kind: EvidenceKind
    provenance: Provenance


class EvidenceView(SkillFinding):
    id: UUID
    original_skill: str
    original_kind: EvidenceKind
    state: ReviewState
    document_id: UUID | None = None
    project_id: UUID | None = None
    reviewed_at: datetime | None = None


class SkillView(InputModel):
    key: str
    name: str
    aliases: tuple[str, ...]
    related: tuple[str, ...]
    evidence: tuple[EvidenceView, ...]


class DocumentView(InputModel):
    id: UUID
    kind: DocumentKind
    filename: str
    sha256: str
    project_id: UUID | None
    metadata: dict
    pages: tuple[str, ...]
    facts: tuple[Fact, ...]
    evidence: tuple[EvidenceView, ...]


class DocumentSummary(InputModel):
    id: UUID
    kind: DocumentKind
    filename: str
    project_id: UUID | None
    created_at: AwareDatetime


class ProjectView(InputModel):
    id: UUID
    title: str
    description: str
    repository_url: HttpUrl | None
    document_id: UUID


class ReviewedFact(InputModel):
    document_id: UUID
    fact: Fact


class ProfileView(InputModel):
    user_id: UUID
    information: ProfileInfo
    preferences: CareerPreferences
    reviewed_facts: tuple[ReviewedFact, ...]
    skills: tuple[SkillView, ...]
    projects: tuple[ProjectView, ...]
