"""Static checks for the board's JavaScript (issue #123):  python scripts/check_js.py [--all]

The board is plain ES modules with no build step, so nothing compiled it and nothing caught a misspelled import or
a name used but never defined before it reached the table. This runs two checkers from node_modules (install them
once with ``npm ci``; CI does the same):

* ESLint (eslint.config.mjs): the recommended rules over web/js. Any error fails the check.
* The TypeScript checker (jsconfig.json, checkJs, nothing emitted). The board has no type annotations, so most of
  what it reports is the checker not knowing a DOM element's kind or an object's shape (about 90 such reports in
  Dec 2026). Those are listed with ``--all`` and do not fail. These error codes do, because each is always a
  mistake: a syntax error (TS1xxx), a name that does not exist (TS2304, TS2552), an import of a module or a name
  that is not there (TS2305, TS2307, TS2614, TS2724), a const or an import assigned (TS2588, TS2632), a name
  declared twice (TS2300, TS2451) or used before it is declared (TS2448).

Needs Node.js. Exit code 0 when both pass. CI runs it (.github/workflows/ci.yml).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FATAL = {"TS2300", "TS2304", "TS2305", "TS2307", "TS2448", "TS2451", "TS2552", "TS2588", "TS2614", "TS2632", "TS2724"}
LINE = re.compile(r"^(?P<where>.+?\(\d+,\d+\)): error (?P<code>TS\d+): (?P<msg>.*)$")


def node(*args: str) -> subprocess.CompletedProcess[str]:
    exe = shutil.which("node")
    if exe is None:
        sys.exit("Node.js is needed for the JavaScript checks: https://nodejs.org/")
    return subprocess.run([exe, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def main() -> int:
    show_all = "--all" in sys.argv[1:]
    # ESLint prints symbols (a heavy X) a Windows console's code page cannot show: replace them, never crash.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if not (ROOT / "node_modules" / "eslint").is_dir() or not (ROOT / "node_modules" / "typescript").is_dir():
        sys.exit("The checkers are not installed: run  npm ci  in the repo folder first.")

    lint = node("node_modules/eslint/bin/eslint.js", "web/js")
    print(lint.stdout.strip() or "ESLint: no problems.")
    if lint.returncode not in (0, 1):
        print(lint.stderr, file=sys.stderr)

    tsc = node("node_modules/typescript/bin/tsc", "-p", "jsconfig.json", "--pretty", "false")
    fatal, other = [], []
    for line in tsc.stdout.splitlines():
        m = LINE.match(line)
        if not m:
            continue
        code = m["code"]
        (fatal if code in FATAL or code.startswith("TS1") else other).append(line)
    for line in fatal:
        print(line)
    if show_all:
        for line in other:
            print("  (not failing)", line)
    print(f"TypeScript checker: {len(fatal)} failing, {len(other)} not failing (--all lists them).")
    return 1 if fatal or lint.returncode != 0 else 0


if __name__ == "__main__":
    sys.exit(main())
