"""Upgrade the schema with existing personal data in isolated PostgreSQL."""

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from nextmove_ai.profile.models import ProfileInfo
from nextmove_ai.profile.service import create_user, get_profile
from nextmove_ai.storage.database import migrate_database


def test_upgrade_preserves_profile_and_is_repeatable(database):
    # The integration fixture has already provisioned an isolated schema.
    config = Config()
    config.set_main_option("script_location", "nextmove_ai.storage:migrations")
    with database.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "0002")
        assert (
            connection.scalar(text("select version_num from alembic_version")) == "0002"
        )

    user = create_user(database, ProfileInfo(name="Migration Fixture", location="Pune"))
    for _ in range(2):
        migrate_database(database)
        with database.connect() as connection:
            assert (
                connection.scalar(text("select version_num from alembic_version"))
                == "0009"
            )
            assert {"api_access_tokens", "growth_chunks", "workflow_runs"} <= set(
                inspect(connection).get_table_names()
            )
        assert get_profile(database, user).information.location == "Pune"
