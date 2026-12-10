"""Source operator commands. Network discovery is explicit and uses a reviewed seed file."""

import asyncio
import csv
import json
import sys
from pathlib import Path

import httpx
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from nextmove_ai.discovery.sources.base import JsonHttpClient
from nextmove_ai.storage.database import open_database

from .discovery import (
    SUSPENDED_PERMISSION_STATES,
    inspect_employer,
    record_link,
    validate_board,
)
from .models import ReviewedBoardLink
from .registry import coverage, purge_expired, source_records
from .schema import SourceCandidate, SourcePermission
from .seeds import read_seeds


def configure_sources(parser):
    commands = parser.add_subparsers(dest="source_command", required=True)
    scan = commands.add_parser(
        "discover", help="Inspect explicitly approved employer domains."
    )
    scan.add_argument("seeds", type=Path)
    preview = commands.add_parser(
        "seed-plan", help="Validate and sort a reviewed JSON or CSV export offline."
    )
    preview.add_argument("seeds", type=Path)
    evidence = commands.add_parser(
        "record-evidence", help="Record an operator-reviewed board link offline."
    )
    evidence.add_argument("file", type=Path)
    validate = commands.add_parser(
        "validate", help="Validate a discovered board through its documented API."
    )
    validate.add_argument("key")
    commands.add_parser("list", help="Show candidates, permissions and health.")
    commands.add_parser(
        "coverage", help="Compute scoped coverage with verified catalogue rows."
    )
    commands.add_parser(
        "purge", help="Remove expired attributions and their derived indexes."
    )


def discover_file(engine, path: Path, *, slot: int | None = None):
    seeds = read_seeds(path)
    if slot is not None:
        size = 6
        batch_count = (len(seeds) + size - 1) // size
        start = slot % batch_count * size
        seeds = seeds[start : start + size]
    return {seed.key: inspect_employer(engine, seed) for seed in seeds}


async def validate_keys(engine, keys: list[str]):
    async with httpx.AsyncClient(
        timeout=10, follow_redirects=False, trust_env=False
    ) as client:
        http = JsonHttpClient(client)
        outcomes = {}
        for key in keys:
            try:
                outcomes[key] = await validate_board(engine, key, http)
            except ValueError as exc:
                outcomes[key] = {"state": "blocked", "error": str(exc)}
        return outcomes


def pending_validation(engine) -> list[str]:
    with Session(engine) as session:
        return list(
            session.scalars(
                select(SourceCandidate.key)
                .where(
                    SourceCandidate.evidence["can_validate"].as_boolean().is_(True),
                    ~exists().where(
                        SourcePermission.candidate_key == SourceCandidate.key,
                        SourcePermission.status.in_(SUSPENDED_PERMISSION_STATES),
                    ),
                )
                .order_by(
                    SourceCandidate.evidence["last_validation_at"]
                    .as_string()
                    .asc()
                    .nulls_first(),
                    SourceCandidate.discovered_at,
                )
                .limit(8)
            )
        )


def run_sources(args) -> int:
    if args.source_command == "seed-plan":
        try:
            seeds = read_seeds(args.seeds)
        except (OSError, ValueError, csv.Error) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(
            json.dumps(
                [seed.model_dump(mode="json") for seed in seeds],
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0
    engine = open_database()
    try:
        match args.source_command:
            case "discover":
                result = discover_file(engine, args.seeds)
            case "record-evidence":
                if args.file.stat().st_size > 50_000:
                    raise ValueError("Reviewed link file exceeds the 50 KB limit.")
                evidence = ReviewedBoardLink.model_validate_json(args.file.read_bytes())
                result = record_link(
                    engine, evidence.seed, str(evidence.page), str(evidence.ats_link)
                )
            case "validate":
                result = asyncio.run(validate_keys(engine, [args.key]))
            case "list":
                result = source_records(engine)
            case "coverage":
                result = coverage(engine)
            case "purge":
                result = {"removed": purge_expired(engine)}
        print(json.dumps(result, indent=2, default=str, ensure_ascii=False))
        if args.source_command == "validate":
            return int(result[args.key]["state"] != "verified")
    except (OSError, ValueError, csv.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    return 0
