"""CLI entry point for ranking the live stored catalogue."""

import sys
from argparse import ArgumentParser, Namespace
from pathlib import Path
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from nextmove_ai.profile.service import ProfileNotFound
from nextmove_ai.storage.database import open_database

from .models import Method, Weights


def configure_recommendation_parser(parser: ArgumentParser) -> None:
    parser.add_argument("user_id", type=UUID)
    parser.add_argument("--method", choices=list(Method), default=Method.KEYWORD)
    parser.add_argument(
        "--weights", type=Path, help="JSON file with experimental hybrid weights."
    )
    parser.add_argument(
        "--device",
        choices=["cpu", "mps"],
        default="cpu",
        help="MiniLM inference device.",
    )
    parser.add_argument(
        "--local-files-only",
        action="store_true",
        help="Load MiniLM from the existing local model cache.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Keep only listings with established eligibility.",
    )
    parser.add_argument(
        "--limit", type=int, default=10, help="Use 0 to return all ranked listings."
    )


def run_recommendation_command(args: Namespace) -> int:
    from .embeddings import MiniLM
    from .service import recommend

    method = Method(args.method)
    engine = None
    try:
        if args.limit < 0:
            raise ValueError("Recommendation limit cannot be negative.")
        if args.weights and method != Method.HYBRID:
            raise ValueError("Custom weights apply to the hybrid method.")
        weights = (
            Weights.model_validate_json(args.weights.read_bytes())
            if args.weights
            else None
        )
        engine = open_database()
        model = (
            MiniLM(device=args.device, local_files_only=args.local_files_only)
            if method in {Method.HYBRID, Method.SEMANTIC}
            else None
        )
        result = recommend(
            engine,
            args.user_id,
            method=method,
            limit=args.limit,
            strict=args.strict,
            weights=weights,
            embedder=model,
        )
        print(result.model_dump_json(indent=2))
        return 0
    except (OSError, ValueError, RuntimeError, ProfileNotFound) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print(
            "Unable to read the catalogue or write the vector cache. Check PostgreSQL and run nextmove db migrate.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            engine.dispose()
