"""Explicit preferences and feedback, separated from learning labels."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Engine, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .schema import CareerFeedback

FeedbackKind = Literal["opportunity", "project", "application"]


class FeedbackPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    saved: bool | None = None
    irrelevant: bool | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=400)
    missing_requirement: str | None = Field(default=None, min_length=1, max_length=400)
    previously_unknown: bool | None = None
    project_rating: int | None = Field(default=None, ge=1, le=5, strict=True)
    outcome: (
        Literal["applied", "interview", "rejected", "offer", "withdrawn"] | None
    ) = None

    def changes(self, kind: FeedbackKind) -> dict:
        fields = {
            "opportunity": {
                "saved",
                "irrelevant",
                "reason",
                "missing_requirement",
                "previously_unknown",
            },
            "project": {"project_rating", "reason"},
            "application": {"outcome"},
        }
        if not self.model_fields_set or self.model_fields_set - fields[kind]:
            raise ValueError("Provide feedback fields appropriate for this item.")
        return self.model_dump(exclude_unset=True)


class FeedbackView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: FeedbackKind
    target: str
    payload: FeedbackPatch
    provenance: str
    created_at: datetime
    updated_at: datetime


def item(
    engine: Engine, owner: UUID, kind: FeedbackKind, target: UUID
) -> FeedbackView | None:
    with Session(engine) as session:
        row = session.get(CareerFeedback, (owner, kind, str(target)))
        return FeedbackView.model_validate(row) if row else None


def update(
    engine: Engine, owner: UUID, kind: FeedbackKind, target: UUID, patch: FeedbackPatch
) -> None:
    now = datetime.now(UTC)
    payload = patch.changes(kind)
    query = insert(CareerFeedback).values(
        user_id=owner,
        kind=kind,
        target=str(target),
        payload=payload,
        provenance="user-entered",
        created_at=now,
        updated_at=now,
    )
    with Session(engine) as session, session.begin():
        session.execute(
            query.on_conflict_do_update(
                index_elements=["user_id", "kind", "target"],
                set_={
                    "payload": CareerFeedback.payload.op("||")(query.excluded.payload),
                    "updated_at": now,
                },
            )
        )


def remove(engine: Engine, owner: UUID, kind: FeedbackKind, target: UUID) -> None:
    with Session(engine) as session, session.begin():
        session.execute(
            delete(CareerFeedback).where(
                CareerFeedback.user_id == owner,
                CareerFeedback.kind == kind,
                CareerFeedback.target == str(target),
            )
        )


def opportunity_preferences(
    engine: Engine, owner: UUID, *, field: Literal["saved", "irrelevant"]
) -> tuple[UUID, ...]:
    with Session(engine) as session:
        return tuple(
            UUID(key)
            for key in session.scalars(
                select(CareerFeedback.target)
                .where(
                    CareerFeedback.user_id == owner,
                    CareerFeedback.kind == "opportunity",
                    CareerFeedback.payload[field].as_boolean().is_(True),
                )
                .order_by(CareerFeedback.updated_at.desc(), CareerFeedback.target)
            )
        )
