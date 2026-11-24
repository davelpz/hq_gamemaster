"""Stdio MCP relay for Claude Desktop setups without Node.js:  python -m hqgm.relay [URL]

Claude Desktop starts MCP servers as child processes that talk over stdin/stdout. The game server
speaks Streamable HTTP at http://127.0.0.1:8765/mcp. ``npx mcp-remote`` bridges the two and is the
recommended setup (see config/claude_desktop_config.example.json). This module is the same bridge in
Python, for machines without Node (config/claude_desktop_config.relay.example.json).

What it does: forwards ``tools/list`` and ``tools/call`` to the HTTP endpoint and passes the results
back unchanged. What it does not do: resources, prompts, sampling, or anything stateful. The tools
live only in the game server (hqgm.mcp_tools); this process holds no game state.

Each request opens a fresh HTTP session. That costs a few milliseconds on localhost and means the
relay survives the game server being restarted mid-chat: the next call simply reconnects. When the
server is down, a tool call comes back as an MCP error result telling Claude to ask Dave to start it.

Nothing may be printed to stdout here except MCP messages; logs go to stderr.
"""

from __future__ import annotations

import contextlib
import logging
import sys
from collections.abc import AsyncIterator
from typing import Any

import anyio
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from .mcp_tools import INSTRUCTIONS

DEFAULT_URL = "http://127.0.0.1:8765/mcp"
DOWN_MESSAGE = ("The HeroQuest game server is not reachable at {url}. Ask Dave to start it with "
                "'python -m hqgm --open' (or scripts\\run.ps1), then call the tool again.")

log = logging.getLogger("hqgm.relay")


@contextlib.asynccontextmanager
async def upstream(url: str) -> AsyncIterator[ClientSession]:
    """One short-lived, initialized client session against the game server."""
    async with streamable_http_client(url) as streams:
        async with ClientSession(streams[0], streams[1]) as session:
            await session.initialize()
            yield session


def build_relay(url: str = DEFAULT_URL) -> Server[Any]:
    """The stdio-facing server. Kept separate from main() so tests can run it over in-memory streams."""

    async def list_tools(ctx: Any, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        try:
            async with upstream(url) as s:
                return await s.list_tools()
        except Exception as e:  # server down: no tools rather than a crash, Desktop shows the server as empty
            log.warning("list_tools failed: %s", e)
            return types.ListToolsResult(tools=[])

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        try:
            async with upstream(url) as s:
                return await s.call_tool(params.name, params.arguments or {})
        except Exception as e:
            log.warning("call_tool %s failed: %s", params.name, e)
            return types.CallToolResult(is_error=True, content=[
                types.TextContent(type="text", text=DOWN_MESSAGE.format(url=url) + f" ({type(e).__name__}: {e})")])

    return Server("heroquest", title="HeroQuest Table (relay)", instructions=INSTRUCTIONS,
                  on_list_tools=list_tools, on_call_tool=call_tool)


async def _serve(url: str) -> None:
    server = build_relay(url)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL
    anyio.run(_serve, url)


if __name__ == "__main__":
    main()
