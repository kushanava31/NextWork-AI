"""Generated lexical index and persistent public passage embeddings."""

from datetime import datetime
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import Computed, DateTime, ForeignKey, Index, Text, Uuid
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from nextmove_ai.recommendations.schema import Base

SEARCH_EXPRESSION = "to_tsvector('english'::regconfig, title || ' ' || heading || ' ' || keywords || ' ' || excerpt)"


class GrowthChunk(Base):
    __tablename__ = "growth_chunks"
    __table_args__ = (
        Index("ix_growth_chunks_search", "search_vector", postgresql_using="gin"),
        Index("ix_growth_chunks_embedding_model", "embedding_model"),
    )

    opportunity_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("opportunities.id", ondelete="CASCADE"), primary_key=True
    )
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    heading: Mapped[str] = mapped_column(Text)
    start: Mapped[int]
    end: Mapped[int]
    excerpt: Mapped[str] = mapped_column(Text)
    keywords: Mapped[str] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    board: Mapped[str] = mapped_column(Text)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    embedding_model: Mapped[str | None] = mapped_column(Text)
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR(384))
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed(SEARCH_EXPRESSION, persisted=True)
    )
