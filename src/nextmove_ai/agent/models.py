"""Model contracts and operator-visible state."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from nextmove_ai.discovery.models import IndiaLocation
from nextmove_ai.mcp_server.models import Stage

ShortText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
Goal = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Intent(StrictModel):
    objective: Literal[
        "opportunities",
        "projects",
        "profile",
        "evaluation",
        "application",
        "interview",
        "unsupported",
    ]
    role: ShortText | None
    location: IndiaLocation | None
    stage: Stage | None
    check_quality: bool
    match_projects: bool
    analyze_gaps: bool
    min_monthly_stipend_inr: int | None = Field(default=None, ge=1, le=1_000_000)


class Decision(StrictModel):
    action: Literal["tool", "finish"]
    tool: ShortText | None
    arguments_json: Annotated[str, Field(max_length=2400)]
    evidence_steps: Annotated[list[int], Field(max_length=12)]


class Error(StrictModel):
    code: str
    message: str
    retryable: bool = False


class Status(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    DENIED = "denied"
    CANCELLED = "cancelled"


class Limits(StrictModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    max_tool_calls: int = Field(default=8, ge=1, le=12)
    max_seconds: float = Field(default=60, gt=0, le=180)
    max_tokens: int = Field(default=48000, ge=2500, le=100000)
    max_model_calls: int = Field(default=12, ge=1, le=18)


class Usage(StrictModel):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    # Unknown charges may accompany interrupted requests without usage metadata.
    complete: bool = True

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens

    def merge(self, other: "Usage") -> "Usage":
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            complete=self.complete and other.complete,
        )


class ModelEvent(StrictModel):
    request: int
    provider: str
    model: str
    kind: Literal["intent", "plan"]
    attempt: int
    status: Literal["running", "ok", "error", "interrupted"]
    started_at: datetime
    finished_at: datetime | None = None
    usage: Usage | None = None
    error_code: str | None = None


class Observation(StrictModel):
    step: int
    tool: str
    status: Literal["ok", "error", "running"]
    attempt: int = 1
    insight: dict = Field(default_factory=dict)
    evidence: tuple[dict, ...] = ()
    model_data: dict = Field(default_factory=dict)
    error: Error | None = None


class RunResult(StrictModel):
    run_id: UUID
    status: Status
    intent: Intent | None
    summary: str
    observations: tuple[Observation, ...]
    usage: Usage
    estimated_usd: str | None = None
    error: Error | None = None
