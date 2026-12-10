"""The game's version (hqgm.__version__, hqgm/version.py): one number, shown by the server, the board and Claude."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from fastapi.testclient import TestClient

import hqgm
from hqgm import gm_tools, version
from hqgm.server import create_app
from hqgm.store import DocStore

ROOT = Path(__file__).resolve().parent.parent


def test_the_version_is_written_in_one_place():
    """pyproject.toml reads hqgm.__version__ instead of holding its own copy (which stayed 0.1.0 for months)."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" not in project["project"] and "version" in project["project"]["dynamic"]
    assert project["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "hqgm.__version__"}
    assert re.fullmatch(r"\d+\.\d+\.\d+", hqgm.__version__)


def test_the_build_label():
    b = version.build_info()
    assert b["version"] == hqgm.__version__
    label = version.build_label()
    assert label.startswith(hqgm.__version__)
    if b["commit"]:                                     # in a checkout: the commit, and whether it has changes
        assert b["commit"] in label and (", changed" in label) == b["changed"]


def test_without_git_the_label_is_the_version(monkeypatch):
    monkeypatch.setattr(version, "_git", lambda *args: None)
    version.build_info.cache_clear()
    try:
        assert version.build_info() == {"version": hqgm.__version__, "commit": None, "changed": False}
        assert version.build_label() == hqgm.__version__
    finally:
        version.build_info.cache_clear()


def test_the_server_and_claude_report_it(tmp_path):
    with TestClient(create_app(tmp_path / "session.json")) as c:
        v = c.get("/api/version").json()
        assert v["version"] == hqgm.__version__ and v["label"] == version.build_label()
        sit = c.portal.call(gm_tools.get_situation, c.app.state.store)
        assert sit["build"] == version.build_label()


def test_the_mcp_server_carries_the_version():
    from hqgm.mcp_tools import build_mcp
    mcp = build_mcp(DocStore(), ROOT / "data" / "cards.json")
    assert mcp.version == hqgm.__version__               # what an MCP client sees when it connects
