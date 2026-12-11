"""Store beta cohort assignment and opt-in research data."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "email_challenges",
        sa.Column(
            "analytics_opt_in", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )
    op.add_column(
        "email_invites",
        sa.Column(
            "id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
    )
    op.create_unique_constraint("uq_email_invites_id", "email_invites", ["id"])
    for table in ("email_invites", "email_identities"):
        op.add_column(table, sa.Column("cohort", sa.Text(), nullable=True))
    op.add_column(
        "email_identities",
        sa.Column("analytics_opted_in_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "beta_events",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("event", sa.Text(), primary_key=True),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_beta_events_day", "beta_events", ["day"])
    op.create_table(
        "beta_research",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kind", sa.Text(), primary_key=True),
        sa.Column("key", sa.Uuid(), primary_key=True),
        sa.Column("answers", JSONB(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_beta_research_kind_recorded_at", "beta_research", ["kind", "recorded_at"]
    )


def downgrade():
    op.drop_column("email_challenges", "analytics_opt_in")
    op.drop_table("beta_research")
    op.drop_table("beta_events")
    op.drop_column("email_identities", "analytics_opted_in_at")
    for table in ("email_invites", "email_identities"):
        op.drop_column(table, "cohort")
    op.drop_constraint("uq_email_invites_id", "email_invites", type_="unique")
    op.drop_column("email_invites", "id")
