"""Add a dedicated, source-authorized programme catalogue."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "programme_opportunities",
        sa.Column(
            "candidate_key",
            sa.Text(),
            sa.ForeignKey("source_candidates.key", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("external_id", sa.Text(), primary_key=True),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("india_locations", ARRAY(sa.Text()), nullable=False),
        sa.Column("deadline", sa.Date()),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retain_until", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_programme_opportunities_category", "programme_opportunities", ["category"]
    )
    op.create_index(
        "ix_programme_opportunities_retain_until",
        "programme_opportunities",
        ["retain_until"],
    )


def downgrade():
    op.drop_table("programme_opportunities")
