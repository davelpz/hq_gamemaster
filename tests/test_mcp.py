"""MCP tools over real Streamable HTTP with the SDK client, and the same tools through the stdio relay.

These are the pytest version of scripts/smoke_mcp.py. They need no browser: the server seeds
game/state on first run.
"""

from __future__ import annotations

import json
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from hqgm.relay import DOWN_MESSAGE

pytestmark = pytest.mark.anyio

TOOLS = {"get_doc", "write_doc", "list_docs", "roll_dice", "draw_treasure", "reset_deck", "lookup_card", "open_door"}


def payload(result):
    if getattr(result, "structured_content", None):
        return result.structured_content
    return json.loads(result.content[0].text)


async def exercise(s: ClientSession) -> None:
    """The checks shared by the direct and the relayed client."""
    assert TOOLS <= {t.name for t in (await s.list_tools()).tools}

    seeded = payload(await s.call_tool("get_doc", {"path": "game/state"}))
    assert seeded["exists"] and seeded["data"]["board"]["name"] == "The Trial"   # the server seeds a game (M3)
    created = payload(await s.call_tool("write_doc", {"path": "game/state", "op": "set",
                                                      "data": {"round": 1, "phase": "heroes", "log": []}}))
    assert created["ok"] and created["rev"] == seeded["data"]["rev"] + 1

    state = payload(await s.call_tool("get_doc", {"path": "game/state"}))
    assert state["data"]["by"] == "zargon"

    ok = payload(await s.call_tool("write_doc", {"path": "game/state", "data": {"note": {"ts": "$now"}},
                                                 "if_version": state["version"]}))
    assert ok["ok"] and ok["rev"] == created["rev"] + 1

    stale = payload(await s.call_tool("write_doc", {"path": "game/state", "data": {"round": 9},
                                                    "if_version": state["version"]}))
    assert stale["ok"] is False and stale["error"] == "version_conflict" and stale["version"] == ok["version"]

    roll = payload(await s.call_tool("roll_dice", {"combat": 3, "red": 2}))
    assert len(roll["combat"]) == 3 and len(roll["red"]) == 2 and roll["redTotal"] == sum(roll["red"])

    card = payload(await s.call_tool("draw_treasure", {"hero": "elf", "round": 1}))
    assert card["ok"] and card["text"] and card["leftInDeck"] in (23, 24)


async def test_mcp_tools_over_http(live_server):
    async with streamable_http_client(live_server.mcp_url) as streams:
        async with ClientSession(streams[0], streams[1]) as s:
            await s.initialize()
            await exercise(s)


async def test_mcp_tools_through_stdio_relay(live_server):
    params = StdioServerParameters(command=sys.executable, args=["-m", "hqgm.relay", live_server.mcp_url])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            await exercise(s)


async def test_relay_explains_when_game_server_is_down():
    from conftest import free_port
    url = f"http://127.0.0.1:{free_port()}/mcp"   # nothing listens here
    params = StdioServerParameters(command=sys.executable, args=["-m", "hqgm.relay", url])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            assert (await s.list_tools()).tools == []
            result = await s.call_tool("get_doc", {"path": "game/state"})
            assert result.is_error and DOWN_MESSAGE.split(" at ")[0] in result.content[0].text


async def test_zargon_finishing_without_attacks_starts_the_next_round(live_server):
    """M4: the server, not the board, starts the round after Claude writes zargonDone with nothing to defend."""
    async with streamable_http_client(live_server.mcp_url) as streams:
        async with ClientSession(streams[0], streams[1]) as s:
            await s.initialize()
            state = payload(await s.call_tool("get_doc", {"path": "game/state"}))
            await s.call_tool("write_doc", {"path": "game/state", "if_version": state["version"],
                                            "data": {"phase": "zargon", "active": None, "turn": None}})
            state = payload(await s.call_tool("get_doc", {"path": "game/state"}))
            res = payload(await s.call_tool("write_doc", {"path": "game/state", "if_version": state["version"],
                                                          "data": {"zargonDone": True, "pending": []}}))
            assert res["ok"]
            after = payload(await s.call_tool("get_doc", {"path": "game/state"}))["data"]
            assert after["round"] == 2 and after["phase"] == "heroes" and after["active"] == "barbarian"
