"""Shared fixtures. ``live_server`` runs the real app under uvicorn on a free port in a background
thread, for tests that need real HTTP (the MCP client, the stdio relay, Playwright)."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
import uvicorn
from rigs import Dice, free_port

from hqgm import dice, editor, server, tts
from hqgm.mind import KEY_VARIABLE
from hqgm.server import create_app


@pytest.fixture(autouse=True)
def _testclient_host(monkeypatch: pytest.MonkeyPatch) -> None:
    """Starlette's TestClient sends Host: testserver, which the real server refuses (issue #116). Tests only."""
    monkeypatch.setattr(server, "LOCAL_HOSTS", (*server.LOCAL_HOSTS, "testserver"))


@pytest.fixture(autouse=True)
def _custom_quests_in_tmp(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    """The quest editor writes custom quests (issue #183): no test may write into the repo's data/quests/custom,
    and none sees Dave's own custom quests. Each test gets an empty folder of its own."""
    monkeypatch.setattr(editor, "CUSTOM_DIR", tmp_path_factory.mktemp("custom-quests"))


@pytest.fixture(autouse=True)
def _no_claude_account(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    """No test may reach the real Claude API, whatever key or sign-in this computer has: that costs money."""
    for name in [n for n in os.environ if n.startswith("ANTHROPIC_")] + [KEY_VARIABLE]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path_factory.mktemp("no-claude")))


@dataclass
class LiveServer:
    url: str        # http://127.0.0.1:<port>/
    mcp_url: str    # http://127.0.0.1:<port>/mcp
    save: Path
    speaker: tts.Speaker   # the server voice: off (no model files) unless a test hands it an engine


@pytest.fixture
def live_server(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[LiveServer]:
    """The game server on a free port, playing one save file; with ``@pytest.mark.slots`` it keeps campaign save
    slots in the test's folder instead (``save`` is then the first slot's file)."""
    port = free_port()
    slots = request.node.get_closest_marker("slots") is not None
    save = tmp_path / ("campaigns/my-campaign/session.json" if slots else "session.json")
    # The server voice points at an empty model folder, so the board uses the browser's voice whatever is
    # installed on this machine; a test that wants the server voice calls speaker.set_engine().
    speaker = tts.Speaker(tts.load_config(), cache_dir=tmp_path / "tts", model_dir=tmp_path / "no-model")
    app = create_app(None, speaker, saves_dir=tmp_path) if slots else create_app(save, speaker)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started:
        if time.time() > deadline or not thread.is_alive():
            raise RuntimeError("uvicorn did not start")
        time.sleep(0.05)
    try:
        yield LiveServer(f"http://127.0.0.1:{port}/", f"http://127.0.0.1:{port}/mcp", save, speaker)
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
