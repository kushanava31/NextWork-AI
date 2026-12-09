"""REST credentials and shared request counters."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nextmove_ai.automation.schema import Base


class AccessToken(Base):
    __tablename__ = "api_access_tokens"

    digest: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RateCounter(Base):
    __tablename__ = "api_rate_counters"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    bucket: Mapped[int]
    count: Mapped[int]


class BetaFeedback(Base):
    __tablename__ = "beta_feedback"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    answers: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
