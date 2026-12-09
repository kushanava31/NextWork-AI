"""Application previews and immutable state transitions."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nextmove_ai.agent.schema import Base


class ApplicationRow(Base):
    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "opportunity_id",
            "mode",
            name="uq_applications_user_opportunity_mode",
        ),
        UniqueConstraint(
            "user_id", "posting_key", "mode", name="uq_applications_user_posting_mode"
        ),
        CheckConstraint("mode IN ('manual', 'fixture')", name="mode"),
        CheckConstraint(
            "state IN ('manual','reported','paused','preview','approved','submitting','submitted','unknown')",
            name="state",
        ),
        CheckConstraint(
            "((state IN ('approved','submitting','submitted','unknown')) = (approved_at IS NOT NULL)) "
            "AND ((state = 'submitted') = (receipt IS NOT NULL))",
            name="state_metadata",
        ),
        Index("ix_applications_user_updated", "user_id", "updated_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    opportunity_id: Mapped[UUID] = mapped_column(ForeignKey("opportunities.id"))
    mode: Mapped[str] = mapped_column(Text)
    posting_key: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(Text)
    preview: Mapped[dict] = mapped_column(JSONB)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    receipt: Mapped[str | None] = mapped_column(Text)
    issue: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ApplicationEvent(Base):
    __tablename__ = "application_events"
    __table_args__ = (
        Index("ix_application_events_application_id", "application_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[UUID] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE")
    )
    state: Mapped[str] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(Text)
    issue: Mapped[str | None] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
