"""Load the same SQLAlchemy metadata for Alembic tooling and the application."""

from alembic import context

from nextmove_ai.api.schema import Base
from nextmove_ai.storage.database import database_url, lock_writes, open_database


def include_name(name, type_, parent_names) -> bool:
    # Reflected tables in the current schema have an implicit schema in Alembic's
    # comparison, while the version table below is explicitly schema-qualified.
    return type_ != "table" or name != "alembic_version"


def run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        version_table_schema=connection.dialect.default_schema_name,
        include_name=include_name,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=database_url(),
        target_metadata=Base.metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
elif (connection := context.config.attributes.get("connection")) is not None:
    run_migrations(connection)
else:
    engine = open_database()
    try:
        with engine.begin() as connection:
            lock_writes(connection)
            run_migrations(connection)
    finally:
        engine.dispose()
