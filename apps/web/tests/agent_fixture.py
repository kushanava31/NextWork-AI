"""Opt-in integration-test server with the real API and MCP tools.

Only the LLM planner is deterministic. The fixture is never loaded by the
production frontend or by the ordinary API command.
"""

import os
from contextlib import asynccontextmanager

from nextmove_ai.agent.mcp import connect_tools
from nextmove_ai.agent.models import Usage
from nextmove_ai.api.app import create_app

if os.environ.get("NEXTMOVE_TEST_AGENT") != "1":
    raise RuntimeError("This server is for explicitly enabled frontend tests only.")


class TestReasoner:
    name = "frontend-integration-test-planner"

    def __init__(self):
        self.step = 0

    async def decide(self, request):
        actions = [
            dict(
                objective="opportunities",
                role=None,
                location=None,
                stage=None,
                check_quality=False,
                match_projects=False,
                analyze_gaps=False,
            ),
            dict(
                action="tool",
                tool="search_opportunities",
                arguments_json='{"limit": 3}',
                evidence_steps=[],
            ),
            dict(action="finish", tool=None, arguments_json="{}", evidence_steps=[1]),
        ]
        result = request.output_type.model_validate(actions[self.step])
        self.step += 1
        return result, Usage(input_tokens=10, output_tokens=5)


@asynccontextmanager
async def backend(engine, user_id, _model):
    async with connect_tools(
        user_id, engine.url.render_as_string(hide_password=False)
    ) as tools:
        yield TestReasoner(), tools


app = create_app(agent_backend=backend, user_limit=500, peer_limit=1000)
