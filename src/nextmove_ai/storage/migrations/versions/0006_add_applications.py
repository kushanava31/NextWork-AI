"""persist assisted application previews, approvals and outcomes

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "applications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "opportunity_id",
            sa.Uuid(),
            sa.ForeignKey("opportunities.id"),
            nullable=False,
        ),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("posting_key", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("preview", JSONB(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("receipt", sa.Text()),
        sa.Column("issue", sa.Text()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "user_id",
            "opportunity_id",
            "mode",
            name="uq_applications_user_opportunity_mode",
        ),
        sa.UniqueConstraint(
            "user_id", "posting_key", "mode", name="uq_applications_user_posting_mode"
        ),
        sa.CheckConstraint(
            "mode IN ('manual', 'fixture')", name=op.f("ck_applications_mode")
        ),
        sa.CheckConstraint(
            "state IN ('manual','reported','paused','preview','approved','submitting','submitted','unknown')",
            name=op.f("ck_applications_state"),
        ),
        sa.CheckConstraint(
            "((state IN ('approved','submitting','submitted','unknown')) = (approved_at IS NOT NULL)) "
            "AND ((state = 'submitted') = (receipt IS NOT NULL))",
            name=op.f("ck_applications_state_metadata"),
        ),
    )
    op.create_index(
        "ix_applications_user_updated", "applications", ["user_id", "updated_at"]
    )
    op.create_table(
        "application_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "application_id",
            sa.Uuid(),
            sa.ForeignKey("applications.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("digest", sa.Text(), nullable=False),
        sa.Column("issue", sa.Text()),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_application_events_application_id",
        "application_events",
        ["application_id", "id"],
    )


def downgrade() -> None:
    op.drop_table("application_events")
    op.drop_table("applications")
