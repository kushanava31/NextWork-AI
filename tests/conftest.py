"""Shared disposable PostgreSQL schemas for integration tests."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import inspect
from sqlalchemy.schema import CreateSchema, DropSchema

from nextmove_ai.storage.database import migrate_database, open_database


@pytest.fixture
def database():
    url = os.environ.get("NEXTMOVE_TEST_DATABASE_URL")
    if not url:
        pytest.skip(
            "NEXTMOVE_TEST_DATABASE_URL is required for PostgreSQL integration tests"
        )
    name = f"nextmove_test_{uuid4().hex}"
    admin = open_database(url)
    with admin.begin() as connection:
        connection.execute(CreateSchema(name))
    engine = open_database(
        url, connect_args={"options": f"-csearch_path={name},public"}
    )
    try:
        migrate_database(engine)
        assert {
            "opportunities",
            "profiles",
            "opportunity_embeddings",
            "growth_chunks",
            "agent_runs",
            "agent_tool_executions",
            "applications",
            "application_events",
            "integration_connections",
            "automation_preferences",
            "workflow_runs",
            "mail_signals",
            "career_notifications",
            "recommendation_snapshots",
            "api_access_tokens",
            "api_rate_counters",
        } <= set(inspect(engine).get_table_names(schema=name)), (
            "Integration tests must write to their isolated schema."
        )
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(DropSchema(name, cascade=True))
        admin.dispose()
