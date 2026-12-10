"""Relational schema for the opportunity catalogue and ingestion audit trail."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    identity_key: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(Text, unique=True)


class SourceBoard(Base):
    __tablename__ = "source_boards"
    __table_args__ = (UniqueConstraint("source_id", "region", "slug"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    key: Mapped[str] = mapped_column(Text, unique=True)
    region: Mapped[str] = mapped_column(Text)
    slug: Mapped[str] = mapped_column(Text)
    configuration: Mapped[dict] = mapped_column(JSONB)


class OpportunityRow(Base):
    __tablename__ = "opportunities"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'unavailable')", name="status"),
        Index("ix_opportunities_status_last_seen", "status", "last_seen_at"),
        Index(
            "ix_opportunities_india_locations",
            "india_locations",
            postgresql_using="gin",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    title: Mapped[str] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    india_locations: Mapped[list[str]] = mapped_column(ARRAY(Text))
    employment_type: Mapped[str] = mapped_column(Text)
    career_stage: Mapped[str] = mapped_column(Text, index=True)
    fresher_eligible: Mapped[bool | None] = mapped_column(Boolean)
    canonical_application_url: Mapped[str] = mapped_column(Text)
    canonical_source_url: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OpportunitySourceRow(Base):
    __tablename__ = "opportunity_sources"
    __table_args__ = (
        UniqueConstraint("board_id", "external_id"),
        UniqueConstraint("opportunity_id", "board_id"),
        CheckConstraint("misses >= 0", name="misses"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_id: Mapped[UUID] = mapped_column(ForeignKey("opportunities.id"))
    board_id: Mapped[int] = mapped_column(ForeignKey("source_boards.id"))
    external_id: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    application_url: Mapped[str] = mapped_column(Text)
    url_key: Mapped[str] = mapped_column(Text, index=True)
    match_key: Mapped[str | None] = mapped_column(Text, index=True)
    normalized: Mapped[dict] = mapped_column(JSONB)
    raw_record: Mapped[str] = mapped_column(Text)
    retain_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True
    )
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    available: Mapped[bool] = mapped_column(Boolean)
    misses: Mapped[int] = mapped_column(Integer)


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    __table_args__ = (
        CheckConstraint("mode IN ('import', 'revalidate')", name="mode"),
        CheckConstraint(
            "status IN ('running', 'ok', 'partial', 'failed', 'superseded')",
            name="status",
        ),
        Index("ix_ingestion_runs_board_id_id", "board_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    board_id: Mapped[int] = mapped_column(ForeignKey("source_boards.id"))
    mode: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    api_url: Mapped[str | None] = mapped_column(Text)
    raw_count: Mapped[int] = mapped_column(Integer)
    seen_count: Mapped[int] = mapped_column(Integer)
    missing_count: Mapped[int] = mapped_column(Integer)


class OpportunityCheck(Base):
    __tablename__ = "opportunity_checks"
    __table_args__ = (
        UniqueConstraint("opportunity_source_id", "run_id"),
        CheckConstraint(
            "outcome IN ('seen', 'missing', 'unavailable')", name="outcome"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    opportunity_source_id: Mapped[int] = mapped_column(
        ForeignKey("opportunity_sources.id")
    )
    run_id: Mapped[int] = mapped_column(ForeignKey("ingestion_runs.id"), index=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(Text)
    raw_record: Mapped[str | None] = mapped_column(Text)


class IngestionError(Base):
    __tablename__ = "ingestion_errors"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("ingestion_runs.id"), index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(Text)
    message: Mapped[str] = mapped_column(Text)
    raw_record: Mapped[str | None] = mapped_column(Text)
