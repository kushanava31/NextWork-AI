"""Connect to the packaged, profile-bound MCP server through STDIO."""

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

from mcp import ClientSession, McpError, StdioServerParameters
from mcp.client.stdio import stdio_client

from nextmove_ai.source_intelligence.access import policy_required

from .models import Error
from .provider import AgentError
from .tools import TOOLS


@dataclass(frozen=True)
class MCPTools:
    _session: ClientSession
    names: frozenset[str]
    default_role: str | None = None

    async def call(self, name: str, arguments: dict) -> dict:
        if name not in self.names:
            raise AgentError(
                Error(
                    code="tool_unavailable",
                    message="The requested tool is unavailable.",
                )
            )
        try:
            result = await self._session.call_tool(name, arguments)
        except McpError as exc:
            raise AgentError(
                Error(
                    code="mcp_error",
                    message="The MCP request failed.",
                    retryable=exc.error.code == -32603,
                )
            ) from None
        if result.isError or result.structuredContent is None:
            raise AgentError(
                Error(
                    code="tool_failed",
                    message="The career tool could not return usable data.",
                )
            )
        return result.structuredContent


@asynccontextmanager
async def connect_tools(
    user_id: UUID, database_url: str, *, default_role: str | None = None
) -> AsyncIterator[MCPTools]:
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-m", "nextmove_ai.mcp_server"],
        env={
            "NEXTMOVE_MCP_USER_ID": str(user_id),
            "NEXTMOVE_DATABASE_URL": database_url,
            "NEXTMOVE_SOURCE_POLICY_REQUIRED": "true" if policy_required() else "false",
        },
    )
    async with (
        stdio_client(parameters) as (read, write),
        ClientSession(read, write) as session,
    ):
        async with asyncio.timeout(10):
            await session.initialize()
            advertised = await session.list_tools()
        available = frozenset(
            tool.name
            for tool in advertised.tools
            if tool.name in TOOLS
            and tool.annotations is not None
            and tool.annotations.readOnlyHint
        )
        yield MCPTools(session, available, default_role)
