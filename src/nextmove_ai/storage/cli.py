"""Phase 2 database commands."""

import asyncio
import json
import sys
from argparse import ArgumentParser, Namespace
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

import httpx
from alembic.util import CommandError
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from nextmove_ai.discovery.directory import load_directory, select_boards
from nextmove_ai.discovery.models import Board, CareerStage, IndiaLocation, Provider
from nextmove_ai.discovery.service import DiscoveryQuery
from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.source_intelligence.access import policy_required

from .database import migrate_database, open_database
from .ingestion import Mode, ingest
from .queries import revalidation_boards, search, statistics


def configure_database_parser(parser: ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="db_command", required=True)
    commands.add_parser("migrate", help="Apply pending PostgreSQL migrations.")
    commands.add_parser(
        "stats", help="Show stored counts and recent ingestion outcomes."
    )

    for name, help_text in (
        (
            "import",
            "Collect the configured public boards and store their latest listings.",
        ),
        ("revalidate", "Refresh listings already tracked in the database."),
    ):
        command = commands.add_parser(name, help=help_text)
        if name == "import":
            command.add_argument(
                "--directory", type=Path, help="Load company boards from a TOML file."
            )
        command.add_argument(
            "--company", action="append", help="Board key. Repeatable."
        )
        command.add_argument(
            "--source", choices=list(Provider), action="append", help="Repeatable."
        )

    jobs = commands.add_parser(
        "search", help="Search the stored catalogue without contacting providers."
    )
    jobs.add_argument(
        "--query", help="Case-insensitive substring in the title and company."
    )
    jobs.add_argument(
        "--id", type=UUID, help="Inspect one stored canonical opportunity."
    )
    jobs.add_argument("--stage", choices=[*CareerStage, "fresher"])
    jobs.add_argument(
        "--status", choices=["active", "unavailable", "all"], default="active"
    )
    jobs.add_argument(
        "--all-locations", action="store_true", help="Include roles outside India."
    )
    jobs.add_argument(
        "--location", choices=list(IndiaLocation), action="append", help="Repeatable."
    )
    jobs.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum displayed. Use 0 for all matches.",
    )
    jobs.add_argument(
        "--include-raw",
        action="store_true",
        help="Include latest original ATS payloads.",
    )


async def _run_ingestion(engine: Engine, boards: tuple[Board, ...], mode: Mode) -> int:
    async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=5)) as client:
        results = await ingest(engine, boards, JsonHttpClient(client), mode)
    print(json.dumps([asdict(result) for result in results], indent=2))
    return int(any(result.status != "ok" for result in results))


def run_database_command(args: Namespace) -> int:
    engine = None
    try:
        engine = open_database()
        if args.db_command == "migrate":
            migrate_database(engine)
            print("PostgreSQL schema is at the latest migration.")
        elif args.db_command == "stats":
            print(json.dumps(statistics(engine), indent=2, default=str))
        elif args.db_command == "search":
            if args.limit < 0:
                raise ValueError("--limit must be zero or greater")
            query = DiscoveryQuery(
                india_only=not args.all_locations and args.id is None,
                locations=tuple(
                    IndiaLocation(location) for location in args.location or ()
                ),
                stage=args.stage,
                text=args.query,
                opportunity_id=args.id,
                limit=args.limit,
            )
            print(
                json.dumps(
                    search(
                        engine,
                        query,
                        status=args.status,
                        include_raw=args.include_raw,
                    ),
                    indent=2,
                    default=str,
                )
            )
        else:
            mode = args.db_command
            if mode == "import":
                if policy_required() and args.directory is None:
                    from nextmove_ai.source_intelligence.registry import (
                        registered_boards,
                    )

                    directory = registered_boards(engine)
                    if not directory:
                        print("No authorized boards are active.")
                        return 0
                else:
                    directory = load_directory(args.directory).boards
            else:
                directory = revalidation_boards(engine)
                if not directory:
                    print(
                        "No stored listings to revalidate. Run nextmove db import first."
                    )
                    return 0
            boards = select_boards(directory, args.company, args.source)
            return asyncio.run(_run_ingestion(engine, boards, mode))
    except (OSError, ValueError, CommandError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
        message = f"Database operation failed ({type(exc).__name__}"
        message += f", SQLSTATE {sqlstate})." if sqlstate else ")."
        print(
            f"{message} Check the PostgreSQL connection and run nextmove db migrate.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            engine.dispose()
    return 0
