"""Typed inputs, previews, and application history."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from nextmove_ai.discovery.models import Provider

Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
ContactField = Literal["email", "phone"]
TextAnswer = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


class ApplicationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class State(StrEnum):
    MANUAL = "manual"
    REPORTED = "reported"
    PAUSED = "paused"
    PREVIEW = "preview"
    APPROVED = "approved"
    SUBMITTING = "submitting"
    SUBMITTED = "submitted"
    UNKNOWN = "unknown"


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ResumeUpload(Record):
    document_id: UUID
    content: bytes = Field(
        repr=False, exclude=True, min_length=1, max_length=10_000_000
    )


class ApplicantAnswers(Record):
    """Applicant-authored corrections and answers, never inferred declarations."""

    first_name: TextAnswer | None = None
    last_name: TextAnswer | None = None
    motivation: TextAnswer | None = None
    reviewed_contact_fields: dict[str, ContactField] = Field(
        default_factory=dict, max_length=4
    )


class FieldInterpretation(Record):
    mapping: ContactField | Literal["manual"]


class DocumentRef(Record):
    id: UUID
    filename: str
    sha256: Digest


class Target(Record):
    opportunity_id: UUID
    employer: str
    job_title: str
    provider: Provider | None
    posting_key: str
    application_url: str
    mode: Literal["manual", "fixture"]
    form_url: str | None = None
    submit_url: str | None = None


class Control(Record):
    name: str
    label: str
    kind: str
    required: bool
    initial_value: str
    constraints: tuple[str | None, ...]


class Form(Record):
    url: str
    action: str
    controls: tuple[Control, ...]


class Answer(Record):
    field: str
    label: str
    value: str
    origin: Literal["profile", "applicant", "draft", "form"]


class Preview(Record):
    target: Target
    resume: DocumentRef | None = None
    form: Form | None = None
    answers: tuple[Answer, ...] = ()
    upload_field: str | None = None
    issues: tuple[str, ...] = ()
    suggested_answer: str | None = None


class Application(Record):
    id: UUID
    state: State
    digest: Digest
    preview: Preview
    approved_at: datetime | None
    updated_at: datetime
    receipt: str | None
    issue: str | None


class HistoryEntry(Record):
    id: UUID
    opportunity_id: UUID
    employer: str
    job_title: str
    application_url: str
    mode: Literal["manual", "fixture"]
    state: State
    updated_at: datetime
