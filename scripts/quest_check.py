"""Check a transcribed quest file:  python scripts/quest_check.py N [book]   (or a path to a .json file)

N is a quest of the base game's Quest Book (data/quests/base/), or of the quest book `book` (a set id, data/sets.json).

Lists every problem hqgm.quests.validate finds, or "looks right". Exit code 1 when something is wrong.
"""

import json
import sys
from pathlib import Path

from hqgm.quests import validate
from hqgm.sets import BASE, quest_file

arg = sys.argv[1] if len(sys.argv) > 1 else "1"
path = Path(arg) if arg.endswith(".json") else quest_file(sys.argv[2] if len(sys.argv) > 2 else BASE, int(arg))
problems = validate(json.loads(path.read_text(encoding="utf-8")))
if problems:
    print(f"{path.name}: {len(problems)} problem(s)")
    for p in problems:
        print("  -", p)
    sys.exit(1)
print(f"{path.name}: looks right")
