"""The rules package's map of itself (hqgm/rules/__init__.py) stays true (issue #79).

The package docstring lists every rules module and names the bottom layer (CLAUDE.md, "Rules layering"). It
went stale once (3 of 20 modules listed), so these tests read the files rather than trust the prose.
"""

from __future__ import annotations

import re
from pathlib import Path

import hqgm.rules as rules

RULES = Path(rules.__file__).parent
MODULES = sorted(p.stem for p in RULES.glob("*.py") if p.stem != "__init__")
BOTTOM = {"geometry", "reveal", "figures", "schema"}


def test_the_package_docstring_lists_every_rules_module():
    doc = rules.__doc__ or ""
    listed = set(re.findall(r"^\* ``(\w+)``", doc, re.MULTILINE))
    assert listed == set(MODULES)


def test_the_bottom_layer_imports_nothing_above_it():
    for name in BOTTOM:
        src = (RULES / f"{name}.py").read_text(encoding="utf-8")
        imported = set(re.findall(r"^from \.(\w+) import", src, re.MULTILINE))
        assert imported <= BOTTOM, f"{name} imports {sorted(imported - BOTTOM)} from above the bottom layer"
