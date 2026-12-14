"""The lock files and pyproject.toml agree (issue #129).

pyproject.toml holds the ranges; requirements.lock and requirements-dev.lock the exact versions CI and Dave install
(made with uv pip compile, the command at the top of each). A range changed without compiling the locks again would
leave CI installing a version the range no longer allows: these tests say so before anyone installs it."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def pins(lock: str) -> dict[str, str]:
    """name -> version of every package a lock file pins (a pin may carry an environment marker)."""
    out = {}
    for line in (ROOT / lock).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?==([^\s;]+)", line)
        if m:
            out[canonicalize_name(m[1])] = m[2]
    return out


@pytest.mark.parametrize("lock, extras", [("requirements.lock", []), ("requirements-dev.lock", ["dev"])])
def test_every_dependency_is_locked_inside_its_range(lock, extras):
    wanted = list(PYPROJECT["project"]["dependencies"])
    for extra in extras:
        wanted += PYPROJECT["project"]["optional-dependencies"][extra]
    locked = pins(lock)
    for spec in wanted:
        req = Requirement(spec)
        name = canonicalize_name(req.name)
        assert name in locked, f"{req.name} is not in {lock}: compile it again (the command is at its top)"
        assert req.specifier.contains(locked[name], prereleases=True), (
            f"{lock} pins {req.name}=={locked[name]}, outside {req.specifier} in pyproject.toml: compile it again")


def test_the_runtime_dependencies_have_an_upper_bound():
    """A new major release is a deliberate upgrade, not something a fresh install picks up by itself."""
    for spec in PYPROJECT["project"]["dependencies"]:
        assert any(s.operator in ("<", "<=", "==", "~=") for s in Requirement(spec).specifier), spec
