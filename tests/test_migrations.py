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
                == "0016"
            )
            assert {"api_access_tokens", "growth_chunks", "workflow_runs"} <= set(
                inspect(connection).get_table_names()
            )
        assert get_profile(database, user).information.location == "Pune"


def test_phase15_upgrades_0009_catalogue_without_granting_rights(database, monkeypatch):
    from datetime import UTC, datetime
    from uuid import uuid4

    from nextmove_ai.discovery.models import Board
    from nextmove_ai.discovery.service import DiscoveryQuery
    from nextmove_ai.storage.queries import search
    from nextmove_ai.storage.schema import (
        Company,
        OpportunityRow,
        OpportunitySourceRow,
        Source,
        SourceBoard,
    )

    config = Config()
    config.set_main_option("script_location", "nextmove_ai.storage:migrations")
    board = Board(
        key="legacy-fixture",
        company="Migration fixture",
        provider="greenhouse",
        slug="legacy-fixture",
        board_url="https://job-boards.greenhouse.io/legacy-fixture",
    )
    listing_id = uuid4()
    now = datetime.now(UTC)
    listing_url = "https://job-boards.greenhouse.io/legacy-fixture/jobs/3"
    with database.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "0009")
        connection.execute(
            Company.__table__.insert().values(
                id=1, identity_key="legacy", name=board.company
            )
        )
        connection.execute(
            Source.__table__.insert().values(id=1, provider=board.provider)
        )
        connection.execute(
            SourceBoard.__table__.insert().values(
                id=1,
                source_id=1,
                company_id=1,
                key=board.key,
                region="global",
                slug=board.slug,
                configuration=board.model_dump(mode="json"),
            )
        )
        connection.execute(
            OpportunityRow.__table__.insert().values(
                id=listing_id,
                company_id=1,
                title="Migration fixture posting",
                location="Pune",
                country="IN",
                india_locations=["pune"],
                employment_type="internship",
                career_stage="internship",
                status="active",
                canonical_application_url=listing_url,
                canonical_source_url=listing_url,
                first_seen_at=now,
                last_seen_at=now,
                last_checked_at=now,
            )
        )
        connection.execute(
            OpportunitySourceRow.__table__.insert().values(
                id=1,
                board_id=1,
                opportunity_id=listing_id,
                external_id="3",
                source_url=listing_url,
                application_url=listing_url,
                url_key="fixture-url",
                normalized={"legacy": True},
                raw_record='{"original":3}',
                first_seen_at=now,
                last_seen_at=now,
                last_checked_at=now,
                available=True,
                misses=0,
            )
        )
    migrate_database(database)
    with database.connect() as connection:
        assert connection.execute(
            text(
                "SELECT raw_record, retain_until FROM opportunity_sources WHERE id = 1"
            )
        ).one() == ('{"original":3}', None)
        assert connection.scalar(text("SELECT count(*) FROM source_permissions")) == 0
    monkeypatch.setenv("NEXTMOVE_SOURCE_POLICY_REQUIRED", "true")
    assert (
        search(database, DiscoveryQuery(opportunity_id=listing_id), status="all") == []
    )


def test_model_event_migration_upgrades_existing_run(database):
    from nextmove_ai.agent.models import Limits
    from nextmove_ai.agent.state import RunStore

    owner = create_user(database)
    store = RunStore(database, owner)
    run = store.begin("Find internships", "fixture", Limits(), None)
    config = Config()
    config.set_main_option("script_location", "nextmove_ai.storage:migrations")
    with database.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "0011")
    migrate_database(database)
    result, trace = store.result(run)
    assert result["model_events"] == [] and result["goal"] == "Find internships"
    assert result["model"] == "fixture" and not trace
