"""Which build of the game is running: the version number and the git commit it came from.

What it owns: :func:`build_info` (the version, the short commit, whether the working tree has uncommitted
changes) and :func:`build_label`, the one-line form shown on the board's Settings panel, in the server's
startup lines and in Claude's get_situation. What it does not own: the number itself (``hqgm.__version__``;
pyproject.toml reads it from there) or when it changes (CLAUDE.md, "Versioning").

The commit is read once, from git, when first asked. Without git or outside a checkout it is None, and the
label is just the version. "Uncommitted changes" counts tracked files only, so Dave's own untracked files in
data/ do not mark a build as changed.
"""

from __future__ import annotations

import functools
import subprocess
from pathlib import Path
from typing import Any

from . import __version__

ROOT = Path(__file__).resolve().parent.parent


def _git(*args: str) -> str | None:
    """One git command's output in the checkout, or None when git is missing, slow or not a repository."""
    try:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


@functools.cache
def build_info() -> dict[str, Any]:
    """``{"version": "0.7.0", "commit": "cf270ec" or None, "changed": bool}``. Read once per process: the
    server shows the code it started with, which is what a forgotten restart needs to reveal."""
    commit = _git("rev-parse", "--short", "HEAD")
    changed = bool(commit) and bool(_git("status", "--porcelain", "--untracked-files=no"))
    return {"version": __version__, "commit": commit or None, "changed": changed}


def build_label() -> str:
    """``0.7.0 (cf270ec)``, ``0.7.0 (cf270ec, changed)`` with uncommitted changes, or ``0.7.0`` without git."""
    b = build_info()
    if not b["commit"]:
        return b["version"]
    return f"{b['version']} ({b['commit']}{', changed' if b['changed'] else ''})"
