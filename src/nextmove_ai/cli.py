"""Command-line entry point for public opportunity discovery."""

import asyncio
import sys
from argparse import ArgumentParser
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID

import httpx
from pydantic import ValidationError

from .agent.cli import configure_agent_parser, run_agent_command
from .automation.cli import configure_parser as configure_automation_parser
from .automation.cli import run_command as run_automation_command
from .discovery.directory import load_directory, select_boards
from .discovery.models import (
    Board,
    CareerStage,
    DiscoveryReport,
    IndiaLocation,
    Provider,
)
from .discovery.service import DiscoveryQuery, discover
from .discovery.sources.base import JsonHttpClient
from .growth.cli import configure_growth_parser, run_growth_command
from .recommendations.cli import (
    configure_recommendation_parser,
    run_recommendation_command,
)
from .source_intelligence.cli import configure_sources, run_sources
from .storage.cli import configure_database_parser, run_database_command
from .trust.cli import configure_trust_parser, run_trust_command


def _parser() -> ArgumentParser:
    parser = ArgumentParser(
        prog="nextmove",
        description="Discover public career opportunities in India. Run nextmove discover to begin.",
    )
    commands = parser.add_subparsers(dest="command")
    boards = commands.add_parser("boards", help="List the configured company boards.")
    boards.add_argument(
        "--directory", type=Path, help="Load company boards from a TOML file."
    )

    jobs = commands.add_parser(
        "discover", help="Fetch and filter current public listings."
    )
    jobs.add_argument(
        "--directory", type=Path, help="Load company boards from a TOML file."
    )
    jobs.add_argument(
        "--company", action="append", help="Board key from nextmove boards. Repeatable."
    )
    jobs.add_argument(
        "--source", choices=list(Provider), action="append", help="Repeatable."
    )
    regions = jobs.add_mutually_exclusive_group()
    regions.add_argument(
        "--all-locations", action="store_true", help="Include roles outside India."
    )
    regions.add_argument(
        "--location", choices=list(IndiaLocation), action="append", help="Repeatable."
    )
    jobs.add_argument(
        "--stage", choices=[*CareerStage, "fresher"], help="Filter by career stage."
    )
    jobs.add_argument(
        "--query", help="Case-insensitive substring in the title or company."
    )
    jobs.add_argument(
        "--id", type=UUID, help="Inspect one opportunity from the current live results."
    )
    jobs.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum displayed. Use 0 for every match.",
    )
    jobs.add_argument("--format", choices=["text", "json"], default="text")
    configure_sources(
        commands.add_parser(
            "sources", help="Review employer boards and source permissions."
        )
    )
    configure_database_parser(
        commands.add_parser("db", help="Manage the PostgreSQL catalogue.")
    )
    configure_recommendation_parser(
        commands.add_parser(
            "recommend", help="Rank the stored catalogue for a profile."
        )
    )
    configure_trust_parser(
        commands.add_parser(
            "trust", help="Check listing provenance, trust and quality."
        )
    )
    configure_growth_parser(
        commands.add_parser(
            "grow", help="Analyze skill demand and retrieve attributed career evidence."
        )
    )
    configure_agent_parser(
        commands.add_parser(
            "agent", help="Run the career agent or inspect a saved run."
        )
    )

    configure_automation_parser(
        commands.add_parser(
            "automation", help="Manage integrations and background workflows."
        )
    )

    return parser


async def _fetch(boards: tuple[Board, ...], query: DiscoveryQuery) -> DiscoveryReport:
    async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=5)) as client:
        return await discover(boards, JsonHttpClient(client), query)


def _print_report(report: DiscoveryReport) -> None:
    for source in report.sources:
        print(
            f"{source.board.key} ({source.board.provider}) [{source.status}] — "
            f"{source.counts.total} listings ({source.raw_count} API records), "
            f"{source.counts.india} India, {source.counts.india_internships} India internships, "
            f"{source.counts.india_freshers} India fresher, "
            f"{source.counts.india_entry_level} India entry-level"
        )
        print(f"  Board: {source.board.board_url}")
        print(f"  API: {source.api_url}")
        if source.error:
            print(f"  {source.board.key}: {source.error}", file=sys.stderr)
        for issue in source.issues:
            print(f"  {source.board.key}: {issue}", file=sys.stderr)
        if source.skipped_unlisted:
            print(f"  Excluded {source.skipped_unlisted} unlisted records.")

    counts = report.counts
    print(
        f"\nTotal: {counts.total} listings, {counts.india} India, "
        f"{counts.internships} internships, {counts.freshers} fresher, "
        f"{counts.entry_level} entry-level."
    )
    print(
        f"India: {counts.india_internships} internships, {counts.india_freshers} fresher, "
        f"{counts.india_entry_level} entry-level."
    )
    print(f"Showing {len(report.results)} of {report.matched} matches.")
    for opportunity in report.results:
        print(f"\n{opportunity.title} — {opportunity.company}")
        print(
            f"  {opportunity.location or 'Unknown location'} | {opportunity.career_stage} | "
            f"{opportunity.work_mode}"
        )
        print(f"  ID: {opportunity.id}")
        print(f"  Source: {opportunity.source_url}")
        print(f"  Apply: {opportunity.application_url}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0

    if args.command == "sources":
        return run_sources(args)
    if args.command == "db":
        return run_database_command(args)
    if args.command == "recommend":
        return run_recommendation_command(args)
    if args.command == "trust":
        return run_trust_command(args)
    if args.command == "grow":
        return run_growth_command(args)
    if args.command == "automation":
        return run_automation_command(args)
    if args.command == "agent":
        return run_agent_command(args)

    try:
        directory = load_directory(args.directory)
    except (OSError, ValueError, ValidationError) as exc:
        parser.error(f"Invalid board directory: {exc}")

    if args.command == "boards":
        for board in directory.boards:
            print(f"{board.key}\t{board.company}\t{board.provider}\t{board.board_url}")
        return 0

    if args.limit < 0:
        parser.error("--limit must be zero or greater")
    try:
        boards = select_boards(directory.boards, args.company, args.source)
    except ValueError as exc:
        parser.error(str(exc))

    query = DiscoveryQuery(
        india_only=not args.all_locations and args.id is None,
        locations=tuple(IndiaLocation(location) for location in args.location or ()),
        stage=args.stage,
        text=args.query,
        opportunity_id=args.id,
        limit=args.limit,
    )
    report = asyncio.run(_fetch(boards, query))
    if args.format == "json":
        print(report.model_dump_json(indent=2))
    else:
        _print_report(report)

    return int(any(source.status != "ok" for source in report.sources))
