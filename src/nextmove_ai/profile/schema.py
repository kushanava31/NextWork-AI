"""Profile tables registered in the shared PostgreSQL metadata."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nextmove_ai.storage.schema import Base


class UserRow(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProfileRow(Base):
    __tablename__ = "profiles"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    information: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PreferencesRow(Base):
    __tablename__ = "career_preferences"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    preferences: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProjectRow(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("id", "user_id"),
        UniqueConstraint("user_id", "source_key"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    source_key: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    repository_url: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DocumentRow(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "source_key"),
        UniqueConstraint("id", "user_id"),
        ForeignKeyConstraint(
            ["project_id", "user_id"], ["projects.id", "projects.user_id"]
        ),
        CheckConstraint(
            "kind IN ('resume', 'research', 'project', 'github')", name="kind"
        ),
        Index("ix_documents_user_created", "user_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(Text)
    source_key: Mapped[str] = mapped_column(Text)
    original_pdf: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    pages: Mapped[list[str]] = mapped_column(JSONB)
    extraction: Mapped[dict] = mapped_column(JSONB)
    facts: Mapped[list[dict]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SkillRow(Base):
    __tablename__ = "skills"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    aliases: Mapped[list[str]] = mapped_column(JSONB)
    related: Mapped[list[str]] = mapped_column(JSONB)


class UserSkillRow(Base):
    __tablename__ = "user_skills"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    skill_key: Mapped[str] = mapped_column(
        ForeignKey("skills.key"), primary_key=True, index=True
    )


class EvidenceRow(Base):
    __tablename__ = "skill_evidence"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "skill_key"], ["user_skills.user_id", "user_skills.skill_key"]
        ),
        ForeignKeyConstraint(
            ["document_id", "user_id"], ["documents.id", "documents.user_id"]
        ),
        ForeignKeyConstraint(
            ["project_id", "user_id"], ["projects.id", "projects.user_id"]
        ),
        UniqueConstraint("user_id", "fingerprint"),
        CheckConstraint(
            "kind IN ('self_reported', 'project', 'research', 'assessment', 'unavailable')",
            name="kind",
        ),
        CheckConstraint(
            "state IN ('pending', 'accepted', 'rejected')", name="review_state"
        ),
        Index("ix_skill_evidence_user_skill", "user_id", "skill_key"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid)
    skill_key: Mapped[str] = mapped_column(Text)
    original_skill: Mapped[str] = mapped_column(ForeignKey("skills.key"))
    document_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    fingerprint: Mapped[str] = mapped_column(Text)
    provenance: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
