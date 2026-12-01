"""Shared fixtures. ``live_server`` runs the real app under uvicorn on a free port in a background
thread, for tests that need real HTTP (the MCP client, the stdio relay, Playwright)."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
import uvicorn
from rigs import Dice

from hqgm import dice
from hqgm.server import create_app


@dataclass
class LiveServer:
    url: str        # http://127.0.0.1:<port>/
    mcp_url: str    # http://127.0.0.1:<port>/mcp
    save: Path


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live_server(tmp_path: Path) -> Iterator[LiveServer]:
    port = free_port()
    save = tmp_path / "session.json"
    server = uvicorn.Server(uvicorn.Config(create_app(save), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started:
        if time.time() > deadline or not thread.is_alive():
            raise RuntimeError("uvicorn did not start")
        time.sleep(0.05)
    try:
        yield LiveServer(f"http://127.0.0.1:{port}/", f"http://127.0.0.1:{port}/mcp", save)
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def rig():
    """rig(faces=..., reds=...) fixes the dice for one test (tests/rigs.py: Dice)."""
    prev = dice._rng

    def set_(faces=("skull",), reds=(1,)):
        dice.set_rng(Dice(faces, reds))
    yield set_
    dice.set_rng(prev)
