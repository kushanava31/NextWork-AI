"""Commands for indexing, retrieval, market analysis and grounded questions."""

import sys
from argparse import ArgumentParser, Namespace
from uuid import UUID

import httpx
from sqlalchemy.exc import SQLAlchemyError

from nextmove_ai.discovery.models import EmploymentType, IndiaLocation, Provider
from nextmove_ai.recommendations.embeddings import MiniLM
from nextmove_ai.storage.database import open_database

from .answers import answer
from .market import role_sample
from .models import Filters, RetrievalMethod
from .provider import OpenAIComposer
from .retrieval import refresh_index, retrieve
from .service import analyze_growth


def _scope(command: ArgumentParser) -> None:
    command.add_argument("--all-locations", action="store_true")
    command.add_argument("--location", choices=list(IndiaLocation))
    command.add_argument("--employment-type", choices=list(EmploymentType))
    command.add_argument("--source", choices=list(Provider))
    command.add_argument("--company")


def _device(command: ArgumentParser) -> None:
    command.add_argument("--device", choices=["cpu", "mps"], default="cpu")
    command.add_argument("--local-files-only", action="store_true")


def configure_growth_parser(parser: ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="growth_command", required=True)
    index = commands.add_parser(
        "index", help="Index the current public job descriptions."
    )
    index.add_argument(
        "--semantic",
        action="store_true",
        help="Compute or reuse local passage embeddings.",
    )
    _device(index)
    market = commands.add_parser(
        "market", help="Summarize a role cohort and optional profile gaps."
    )
    market.add_argument("role")
    market.add_argument("--user-id", type=UUID)
    market.add_argument("--sample-limit", type=int, default=60)
    market.add_argument("--min-sample", type=int, default=10)
    market.add_argument("--early-career-only", action="store_true")
    _scope(market)
    for name in ("retrieve", "ask"):
        command = commands.add_parser(
            name,
            help="Find indexed sources."
            if name == "retrieve"
            else "Answer using cited public excerpts.",
        )
        command.add_argument("query")
        command.add_argument(
            "--method", choices=list(RetrievalMethod), default=RetrievalMethod.KEYWORD
        )
        command.add_argument(
            "--role", help="Restrict retrieval to matching role titles."
        )
        command.add_argument("--limit", type=int, default=12)
        _scope(command)
        _device(command)
        if name == "ask":
            command.add_argument(
                "--provider", choices=["local", "openai"], default="local"
            )


def run_growth_command(args: Namespace) -> int:
    engine = None
    try:
        engine = open_database()
        if args.growth_command == "index":
            embedder = (
                MiniLM(device=args.device, local_files_only=args.local_files_only)
                if args.semantic
                else None
            )
            outcome = refresh_index(engine, embedder=embedder)
        else:
            filters = Filters(
                india_only=not args.all_locations,
                location=args.location,
                employment_type=args.employment_type,
                provider=args.source,
                company=args.company,
            )
            if args.growth_command == "market":
                outcome = analyze_growth(
                    engine,
                    args.role,
                    user_id=args.user_id,
                    filters=filters,
                    sample_limit=args.sample_limit,
                    min_sample=args.min_sample,
                    early_career_only=args.early_career_only,
                )
            else:
                if args.role:
                    scoped, _ = role_sample(
                        engine, args.role, filters=filters, limit=250
                    )
                    filters = filters.model_copy(
                        update={"opportunity_ids": tuple(row["id"] for row in scoped)}
                    )
                method = RetrievalMethod(args.method)
                embedder = (
                    MiniLM(device=args.device, local_files_only=args.local_files_only)
                    if method != RetrievalMethod.KEYWORD
                    else None
                )
                found = retrieve(
                    engine,
                    args.query,
                    filters=filters,
                    method=method,
                    embedder=embedder,
                    limit=args.limit,
                )
                if args.growth_command == "retrieve":
                    outcome = found
                elif args.provider == "openai":
                    with httpx.Client() as client:
                        outcome = answer(
                            args.query,
                            found.passages,
                            OpenAIComposer.from_environment(client),
                        )
                else:
                    outcome = answer(args.query, found.passages)
        print(outcome.model_dump_json(indent=2))
        return 0
    except SQLAlchemyError:
        print(
            "Unable to access the passage index or catalogue. Check PostgreSQL and migrate.",
            file=sys.stderr,
        )
        return 1
    except (LookupError, ValueError, OSError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()
