"""Terminal interface for starting, continuing and inspecting career agent turns."""

import asyncio
import json
import os
import sys
from argparse import ArgumentParser, Namespace
from uuid import UUID

import httpx
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import make_url
from sqlalchemy.exc import SQLAlchemyError

from nextmove_ai.profile.service import ProfileNotFound, get_profile
from nextmove_ai.source_intelligence.access import policy_required
from nextmove_ai.storage.database import database_url, open_database

from .models import Goal, Limits, Observation, Status
from .provider import OpenAIReasoner, hosted_configuration
from .runtime import Orchestrator, hosted_budget
from .state import HistoryUnavailable, RunStore


def configure_agent_parser(parser: ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="agent_command", required=True)
    ask = commands.add_parser("ask", help="Run one bounded career research turn.")
    ask.add_argument("goal")
    ask.add_argument(
        "--hosted",
        action="store_true",
        help="Opt into the configured, budgeted hosted provider.",
    )
    ask.add_argument(
        "--continue", dest="previous", type=UUID, help="Owner-scoped previous run UUID."
    )
    ask.add_argument(
        "--approve-provider",
        action="store_true",
        help="Approve hosted model access for this turn.",
    )
    defaults = Limits()
    ask.add_argument("--max-tools", type=int, default=defaults.max_tool_calls)
    ask.add_argument("--max-seconds", type=float, default=defaults.max_seconds)
    ask.add_argument("--max-tokens", type=int, default=defaults.max_tokens)
    show = commands.add_parser("show", help="Read a saved result and its tool trace.")
    show.add_argument("run_id", type=UUID)


def _approve(approved_flag: bool) -> bool:
    if approved_flag:
        return True
    if not sys.stdin.isatty():
        return False
    try:
        print(
            "Allow the hosted model to receive this goal, previous turn context and bounded evidence metadata? [y/N]",
            file=sys.stderr,
        )
        return input().strip().lower() in {"y", "yes"}
    except EOFError:
        return False


def _trace(item: Observation) -> None:
    # JSON escaping keeps terminal control characters from external data inert.
    message = {
        "step": item.step,
        "tool": item.tool,
        "status": item.status,
        "attempt": item.attempt,
    }
    if item.error:
        message["error"] = item.error.model_dump()
    print(json.dumps(message), file=sys.stderr, flush=True)


def _print(payload: dict) -> None:
    print(json.dumps(payload, indent=2), flush=True)


def _bounded_database_url() -> str:
    url = make_url(database_url())
    options = url.query.get("options", "")
    if not isinstance(options, str):
        raise ValueError("The database URL must contain at most one options parameter.")
    return url.update_query_dict(
        {
            "options": f"{options} -cstatement_timeout=3000".strip(),
            "connect_timeout": "3",
        }
    ).render_as_string(hide_password=False)


def run_agent_command(args: Namespace) -> int:
    try:
        user_id = UUID(os.getenv("NEXTMOVE_MCP_USER_ID", ""))
    except ValueError:
        _print(
            {
                "error": {
                    "code": "identity_required",
                    "message": "Set NEXTMOVE_MCP_USER_ID to a saved profile UUID.",
                }
            }
        )
        return 2
    try:
        url = _bounded_database_url()
        engine = open_database(url, pool_timeout=3)
    except (ValueError, SQLAlchemyError):
        _print(
            {
                "error": {
                    "code": "database_config",
                    "message": "Configure the local PostgreSQL URL.",
                }
            }
        )
        return 2

    try:
        profile = get_profile(engine, user_id)
        store = RunStore(engine, user_id)
        if args.agent_command == "show":
            result, trace = store.result(args.run_id)
            _print(result | {"trace": [item.model_dump(mode="json") for item in trace]})
            return 0
        model = key = None
        pricing = budget = None
        if args.hosted:
            if policy_required():
                _print(
                    {
                        "error": {
                            "code": "provider_unavailable",
                            "message": "Hosted reasoning is unavailable for the source-controlled catalogue.",
                        }
                    }
                )
                return 2
            try:
                model, key = hosted_configuration()
                pricing, budget = hosted_budget()
            except ValueError as exc:
                _print({"error": {"code": "provider_config", "message": str(exc)}})
                return 2

        limits = Limits(
            max_tool_calls=args.max_tools,
            max_seconds=args.max_seconds,
            max_tokens=args.max_tokens,
        )
        goal = TypeAdapter(Goal).validate_python(args.goal)
        try:
            from .mcp import connect_tools
        except ImportError:
            _print(
                {
                    "error": {
                        "code": "mcp_config",
                        "message": "Run with the mcp extra to enable the agent.",
                    }
                }
            )
            return 2

        async def run():
            async with (
                httpx.AsyncClient(
                    timeout=httpx.Timeout(25, connect=5), trust_env=False
                ) as client,
                connect_tools(
                    user_id,
                    url,
                    default_role=next(iter(profile.preferences.target_roles), None),
                ) as tools,
            ):
                runtime = Orchestrator(
                    reasoner=OpenAIReasoner(client, key, model)
                    if model and key
                    else None,
                    tools=tools,
                    store=store,
                    approve=lambda: not args.hosted or _approve(args.approve_provider),
                    trace=_trace,
                    limits=limits,
                    pricing=pricing,
                    budget_usd=budget,
                )
                return await runtime.run(goal, previous=args.previous)

        result = asyncio.run(run())
        _print(result.model_dump(mode="json"))
        return 0 if result.status == Status.COMPLETED else 1
    except (ProfileNotFound, HistoryUnavailable):
        _print(
            {
                "error": {
                    "code": "context_unavailable",
                    "message": "The configured profile or requested run is unavailable.",
                }
            }
        )
    except (ValidationError, ValueError):
        _print(
            {
                "error": {
                    "code": "invalid_input",
                    "message": "Check the goal, execution limits, and token prices.",
                }
            }
        )
    except SQLAlchemyError:
        _print(
            {
                "error": {
                    "code": "database_error",
                    "message": "The local database could not complete the agent request. Check migrations.",
                }
            }
        )
    except (ExceptionGroup, TimeoutError):
        _print(
            {
                "error": {
                    "code": "mcp_connection",
                    "message": "Could not complete the local MCP session.",
                }
            }
        )
    except KeyboardInterrupt:
        _print(
            {"error": {"code": "cancelled", "message": "The agent was interrupted."}}
        )
        return 130
    finally:
        engine.dispose()
    return 2
