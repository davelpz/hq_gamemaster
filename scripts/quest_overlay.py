"""Draw a quest file over the board grid for a visual check:  python scripts/quest_overlay.py N [out.svg] [book]

Writes questN-overlay.svg next to the quest file (or to the path given). Open it in the browser beside the
printed quest map and compare square by square: rock, doors, blocked squares, furniture, monsters, letters.
"""

import json
import sys
from pathlib import Path

from hqgm.quests import overlay_svg
from hqgm.sets import BASE, quest_file

arg = sys.argv[1] if len(sys.argv) > 1 else "1"
path = Path(arg) if arg.endswith(".json") else quest_file(sys.argv[3] if len(sys.argv) > 3 else BASE, int(arg))
out = Path(sys.argv[2]) if len(sys.argv) > 2 else path.with_name(path.stem + "-overlay.svg")
out.write_text(overlay_svg(json.loads(path.read_text(encoding="utf-8"))), encoding="utf-8")
print(f"wrote {out}")
