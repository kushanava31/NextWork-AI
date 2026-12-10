"""Add a source registry without granting rights to any existing board."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "source_candidates",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column(
            "board_id", sa.Integer(), sa.ForeignKey("source_boards.id"), unique=True
        ),
        sa.Column("employer_key", sa.Text(), nullable=False),
        sa.Column("official_domain", sa.Text(), nullable=False),
        sa.Column("career_url", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("region", sa.Text(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("board", JSONB, nullable=False),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("evidence", JSONB, nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.UniqueConstraint("provider", "region", "slug"),
    )
    op.create_index(
        "ix_source_candidates_employer_key", "source_candidates", ["employer_key"]
    )
    op.create_index("ix_source_candidates_state", "source_candidates", ["state"])
    op.create_table(
        "source_permissions",
        sa.Column(
            "candidate_key",
            sa.Text(),
            sa.ForeignKey("source_candidates.key", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("reference", sa.Text(), nullable=False),
        sa.Column("actor", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("policy", JSONB, nullable=False),
    )
    op.create_table(
        "source_validation_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "candidate_key",
            sa.Text(),
            sa.ForeignKey("source_candidates.key", ondelete="SET NULL"),
        ),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("evidence", JSONB, nullable=False),
    )
    op.create_index(
        "ix_source_events_candidate_id",
        "source_validation_events",
        ["candidate_key", "id"],
    )
    op.create_table(
        "source_coverage_metrics",
        sa.Column("slot", sa.Text(), primary_key=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metrics", JSONB, nullable=False),
    )
    op.add_column(
        "opportunity_sources", sa.Column("retain_until", sa.DateTime(timezone=True))
    )
    op.create_index(
        "ix_opportunity_sources_retain_until", "opportunity_sources", ["retain_until"]
    )


def downgrade():
    op.drop_index(
        "ix_opportunity_sources_retain_until", table_name="opportunity_sources"
    )
    op.drop_column("opportunity_sources", "retain_until")
    for table in (
        "source_coverage_metrics",
        "source_validation_events",
        "source_permissions",
        "source_candidates",
    ):
        op.drop_table(table)
