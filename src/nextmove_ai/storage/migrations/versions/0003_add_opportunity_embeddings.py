"""Cache pinned listing embeddings with pgvector.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
    op.create_table(
        "opportunity_embeddings",
        sa.Column("opportunity_id", sa.Uuid(), nullable=False),
        sa.Column("model_key", sa.Text(), nullable=False),
        sa.Column("text_digest", sa.Text(), nullable=False),
        sa.Column("embedding", VECTOR(384), nullable=False),
        sa.Column("embedded_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["opportunity_id"],
            ["opportunities.id"],
            ondelete="CASCADE",
            name=op.f("fk_opportunity_embeddings_opportunity_id_opportunities"),
        ),
        sa.PrimaryKeyConstraint(
            "opportunity_id", "model_key", name=op.f("pk_opportunity_embeddings")
        ),
    )


def downgrade() -> None:
    op.drop_table("opportunity_embeddings")
