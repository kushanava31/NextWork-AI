"""CLI entry point for trust and quality checks."""

import sys
from argparse import ArgumentParser, Namespace
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from nextmove_ai.storage.database import open_database

from .service import assess_stored


def configure_trust_parser(parser: ArgumentParser) -> None:
    parser.add_argument("opportunity_id", type=UUID)
    parser.add_argument(
        "--probe", action="store_true", help="Verify approved HTTPS destinations live."
    )


def run_trust_command(args: Namespace) -> int:
    engine = None
    try:
        engine = open_database()
        report = assess_stored(engine, args.opportunity_id, live=args.probe)
        print(report.model_dump_json(indent=2))
        return 0
    except (LookupError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print(
            "Unable to read the opportunity catalogue. Check PostgreSQL.",
            file=sys.stderr,
        )
        return 1
    finally:
        if engine is not None:
            engine.dispose()
