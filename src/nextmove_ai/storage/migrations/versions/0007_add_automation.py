"""persist external integration and automation state

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def owner():
    return sa.Column(
        "user_id",
        sa.Uuid(),
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )


def timestamp(name):
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade():
    op.create_table(
        "integration_connections",
        owner(),
        sa.Column("kind", sa.Text(), primary_key=True),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("generation", sa.Uuid(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("credential", sa.LargeBinary()),
        sa.Column("settings", JSONB(), nullable=False),
        timestamp("updated_at"),
    )
    op.create_table(
        "automation_preferences", owner(), sa.Column("enabled", JSONB(), nullable=False)
    )
    op.create_table(
        "workflow_runs",
        sa.Column("workflow", sa.Text(), primary_key=True),
        sa.Column("scope", sa.Text(), primary_key=True),
        sa.Column("slot", sa.Text(), primary_key=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("lease", sa.Uuid(), nullable=False),
        timestamp("next_at"),
        timestamp("updated_at"),
        sa.Column("error_code", sa.Text()),
        sa.Column("result", JSONB()),
    )
    op.create_index(
        "ix_workflow_runs_scope_updated", "workflow_runs", ["scope", "updated_at"]
    )
    op.create_table(
        "mail_signals",
        owner(),
        sa.Column("message_key", sa.Text(), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        timestamp("received_at"),
        sa.Column(
            "application_id",
            sa.Uuid(),
            sa.ForeignKey("applications.id", ondelete="SET NULL"),
        ),
    )
    op.create_index(
        "ix_mail_signals_application_received",
        "mail_signals",
        ["application_id", "received_at"],
    )
    op.create_table(
        "career_notifications",
        owner(),
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        timestamp("created_at"),
        sa.Column("calendar_ref", sa.Text()),
    )
    op.create_index(
        "ix_career_notifications_user_created",
        "career_notifications",
        ["user_id", "created_at"],
    )
    op.create_table(
        "recommendation_snapshots",
        owner(),
        timestamp("updated_at"),
        sa.Column("entries", JSONB(), nullable=False),
    )


def downgrade():
    for table in (
        "recommendation_snapshots",
        "career_notifications",
        "mail_signals",
        "workflow_runs",
        "automation_preferences",
        "integration_connections",
    ):
        op.drop_table(table)
