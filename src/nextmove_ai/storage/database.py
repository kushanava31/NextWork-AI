"""Engine configuration and Alembic entry point."""

import os

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, make_url, text


def database_url(value: str | None = None) -> str:
    url = value if value is not None else os.environ.get("NEXTMOVE_DATABASE_URL")
    if not url:
        raise ValueError(
            "Set NEXTMOVE_DATABASE_URL to a postgresql+psycopg connection URL."
        )
    if make_url(url).drivername != "postgresql+psycopg":
        raise ValueError(
            "NEXTMOVE_DATABASE_URL must use the postgresql+psycopg driver."
        )
    return url


def open_database(value: str | None = None, **options) -> Engine:
    return create_engine(
        database_url(value), pool_pre_ping=True, hide_parameters=True, **options
    )


def lock_writes(connection: Connection) -> None:
    """Serialize local ingestion writes across processes without locking network I/O."""
    connection.execute(text("SELECT pg_advisory_xact_lock(1849550012)"))


def migrate_database(engine: Engine) -> None:
    config = Config()
    config.set_main_option("script_location", "nextmove_ai.storage:migrations")
    with engine.begin() as connection:
        lock_writes(connection)
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
