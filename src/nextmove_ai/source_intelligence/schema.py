"""Source registry tables. Established catalogue tables retain their identities."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Date, DateTime, ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nextmove_ai.storage.schema import Base


class SourceCandidate(Base):
    __tablename__ = "source_candidates"
    __table_args__ = (UniqueConstraint("provider", "region", "slug"),)

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    board_id: Mapped[int | None] = mapped_column(
        ForeignKey("source_boards.id"), unique=True
    )
    employer_key: Mapped[str] = mapped_column(Text, index=True)
    official_domain: Mapped[str] = mapped_column(Text)
    career_url: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    region: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text)
    board: Mapped[dict] = mapped_column(JSONB)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence: Mapped[dict] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(Text, index=True)


class SourcePermission(Base):
    __tablename__ = "source_permissions"

    candidate_key: Mapped[str] = mapped_column(
        ForeignKey("source_candidates.key", ondelete="CASCADE"), primary_key=True
    )
    status: Mapped[str] = mapped_column(Text)
    reference: Mapped[str] = mapped_column(Text)
    actor: Mapped[UUID] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    policy: Mapped[dict] = mapped_column(JSONB)


class SourceEvent(Base):
    __tablename__ = "source_validation_events"
    __table_args__ = (Index("ix_source_events_candidate_id", "candidate_key", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_key: Mapped[str | None] = mapped_column(
        ForeignKey("source_candidates.key", ondelete="SET NULL")
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict] = mapped_column(JSONB)


class CoverageSnapshot(Base):
    __tablename__ = "source_coverage_metrics"

    slot: Mapped[str] = mapped_column(Text, primary_key=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    metrics: Mapped[dict] = mapped_column(JSONB)


class Programme(Base):
    __tablename__ = "programme_opportunities"

    candidate_key: Mapped[str] = mapped_column(
        ForeignKey("source_candidates.key", ondelete="CASCADE"), primary_key=True
    )
    external_id: Mapped[str] = mapped_column(Text, primary_key=True)
    category: Mapped[str] = mapped_column(Text, index=True)
    india_locations: Mapped[list[str]] = mapped_column(ARRAY(Text))
    deadline: Mapped[date | None] = mapped_column(Date)
    payload: Mapped[dict] = mapped_column(JSONB)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    retain_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
