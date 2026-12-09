"""Local operator controls for OAuth, workflow preferences, and history."""

import json
import os
import sys
from argparse import ArgumentParser, Namespace
from uuid import UUID

import httpx
from sqlalchemy.exc import SQLAlchemyError

from nextmove_ai.profile.service import ProfileNotFound, get_profile
from nextmove_ai.storage.database import open_database

from .schedule import PERSONAL


def configure_parser(parser: ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="automation_command", required=True)
    authorize = commands.add_parser(
        "authorize", help="Authorize Google through a local OAuth callback."
    )
    authorize.add_argument("integration", choices=("gmail", "calendar"))
    authorize.add_argument(
        "--label", help="An existing Gmail label dedicated to career mail."
    )
    revoke = commands.add_parser(
        "revoke", help="Disconnect locally and revoke the provider grant."
    )
    revoke.add_argument("integration", choices=("gmail", "calendar"))
    setup = commands.add_parser(
        "setup-calendar", help="Create the app's secondary reminder calendar."
    )
    setup.add_argument("--approve", action="store_true", required=True)
    toggle = commands.add_parser("set", help="Enable or disable a personal workflow.")
    toggle.add_argument("workflow", choices=PERSONAL)
    toggle.add_argument("value", choices=("on", "off"))
    commands.add_parser("status", help="Inspect authorization and recent job outcomes.")
    commands.add_parser(
        "notifications", help="Read recent career signals, reminders and briefings."
    )


def run_command(args: Namespace) -> int:
    try:
        from .calendar import setup_calendar
        from .connections import active, connect, disconnect, vault
        from .google import Google, OAuthClient, ProviderError, desktop_grant
        from .queue import set_enabled
        from .views import notifications, status
    except ImportError:
        print(
            "Install the automation extra with uv sync --locked --extra automation.",
            file=sys.stderr,
        )
        return 2

    engine = None
    try:
        user_id = UUID(os.getenv("NEXTMOVE_MCP_USER_ID", ""))
        engine = open_database()
        get_profile(engine, user_id)
        command = args.automation_command
        if command in {"status", "notifications"}:
            result = (
                status(engine, user_id)
                if command == "status"
                else {
                    "notifications": [
                        row.model_dump(mode="json")
                        for row in notifications(engine, user_id, limit=40)
                    ]
                }
            )
        elif command == "set":
            set_enabled(engine, user_id, args.workflow, args.value == "on")
            result = {"workflow": args.workflow, "enabled": args.value == "on"}
        else:
            kind = "calendar" if command == "setup-calendar" else args.integration
            with httpx.Client(
                timeout=httpx.Timeout(8, connect=4), trust_env=False
            ) as http:
                if command == "revoke":
                    try:
                        google = Google(http, OAuthClient.from_environment(kind))
                    except ProviderError:
                        google = None
                    revoked = disconnect(engine, user_id, kind, google)
                    result = {
                        "integration": kind,
                        "local_access": "revoked",
                        "provider_revocation_confirmed": revoked,
                    }
                else:
                    google = Google(http, OAuthClient.from_environment(kind))
                    if command == "authorize":
                        if kind == "gmail" and not args.label:
                            raise ProviderError("dedicated_gmail_label_required")
                        vault()
                        try:
                            active(engine, user_id, kind)
                        except ProviderError as exc:
                            if exc.code != "integration_inactive":
                                raise
                        else:
                            raise ProviderError("revoke_existing_connection_first")

                        def show_url(url):
                            print(
                                "Open this Google authorization URL within three minutes:",
                                file=sys.stderr,
                            )
                            print(url, file=sys.stderr, flush=True)

                        grant = desktop_grant(google, show_url)
                        connect(engine, user_id, google, grant, label=args.label)
                        result = {"integration": kind, "status": "active"}
                    else:
                        setup_calendar(engine, user_id, google)
                        result = {"integration": kind, "calendar": "ready"}
        print(json.dumps(result, indent=2))
        return 0
    except ProviderError as exc:
        print(json.dumps({"error": exc.code}), file=sys.stderr)
    except (ProfileNotFound, ValueError):
        print(
            json.dumps({"error": "invalid_configuration_or_local_profile"}),
            file=sys.stderr,
        )
    except SQLAlchemyError:
        print(json.dumps({"error": "database_operation_failed"}), file=sys.stderr)
    finally:
        if engine is not None:
            engine.dispose()
    return 2
