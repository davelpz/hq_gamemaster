"""Every check at once, in minutes:  python scripts/run_tests.py [topic ...] [--software] [--jobs N] [--anyway]

One after another, with the 3D board drawn by the processor, the full suite took 27 minutes (Dave, 19 Dec 2026: waiting
that long slowed the work down). This runs the same tests side by side, a process per group, with the test browser on
the graphics card:

* ``lint``, ``types``, ``js``: ruff, mypy and scripts/check_js.py;
* ``quick``: everything but the browser tests (``pytest -m "not ui"``);
* one group for each file in tests/ui/, named after it (``3d_board``, ``phone``, ...).

With no topic all of them run: the daily full run. With topics (``run_tests.py phone gameplay``) the four quick groups
run and only those browser files: what a change needs before its pull request.

``--software`` draws on the processor, as plain ``pytest`` and CI do: use it to see whether a failure in a 3D test comes
from the graphics card. A failed group prints its whole output. Exit code 0 when every group passed.

It loads the computer enough to make a game stutter, so it stops when the game server answers on its usual port;
``--anyway`` runs all the same. It never touches that server: each test starts its own on a free port.
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "tests" / "ui"
GAME_PORT = 8765                    # the port python -m hqgm uses by default


def browser_files() -> dict[str, Path]:
    """The browser test files by topic: tests/ui/test_phone.py is ``phone``."""
    return {p.stem.removeprefix("test_"): p for p in sorted(UI.glob("test_*.py"))}


def groups(topics: list[str], temp: Path) -> dict[str, list[str]]:
    """What to run: the name of each group and its command. Slowest first, so with few jobs nothing long is left for
    the end. Each pytest gets its own temporary folder (two would clean up each other's) and no shared cache."""
    files = browser_files()
    py = sys.executable

    def tests(name: str, *what: str) -> list[str]:
        return [py, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--basetemp={temp / name}", *what]

    slow_first = sorted(topics or files, key=lambda t: t not in ("3d_board", "spell_fx"))
    return {t: tests(t, str(files[t])) for t in slow_first} | {
        "quick": tests("quick", "-m", "not ui"),
        "types": [py, "-m", "mypy"],
        "js": [py, "scripts/check_js.py"],
        "lint": [py, "-m", "ruff", "check", "hqgm", "tests", "scripts"],
    }


def run(command: list[str], env: dict[str, str]) -> tuple[int, str, float]:
    start = time.perf_counter()
    r = subprocess.run(command, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode, r.stdout, time.perf_counter() - start


def game_running() -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", GAME_PORT)) == 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Lint, type checks and the tests, side by side.")
    ap.add_argument("topics", nargs="*", metavar="topic", help=f"browser test files: {', '.join(browser_files())} (none: all)")
    ap.add_argument("--software", action="store_true", help="draw 3D on the processor, as CI does")
    ap.add_argument("--jobs", type=int, default=max(2, (os.cpu_count() or 4) // 2), help="groups at a time")
    ap.add_argument("--anyway", action="store_true", help="run while the game server is up")
    args = ap.parse_args()
    unknown = [t for t in args.topics if t not in browser_files()]
    if unknown:
        ap.error(f"no browser test file for {', '.join(unknown)}; there are: {', '.join(browser_files())}")
    if not args.anyway and game_running():
        print(f"The game server is running (port {GAME_PORT}): these tests would make the game stutter.\n"
              "Stop it first, or add --anyway.")
        return 2

    env = os.environ | {"PYTHONIOENCODING": "utf-8", "HQGM_TEST_GPU": "0" if args.software else "1"}
    start, failed = time.perf_counter(), []
    # ignore_cleanup_errors: on Windows a server that is just closing may still hold a file.
    with tempfile.TemporaryDirectory(prefix="hqgm-tests-", ignore_cleanup_errors=True) as temp:
        todo = groups(args.topics, Path(temp))
        print(f"{len(todo)} groups, {args.jobs} at a time: {', '.join(todo)}", flush=True)
        with ThreadPoolExecutor(args.jobs) as pool:
            jobs = {pool.submit(run, command, env): name for name, command in todo.items()}
            for job in as_completed(jobs):
                name, (code, out, took) = jobs[job], job.result()
                last = next((line for line in reversed(out.splitlines()) if line.strip()), "no output")
                print(f"{'ok  ' if code == 0 else 'FAIL'} {name:16} {took:5.0f} s  {last}", flush=True)
                if code:
                    failed.append(name)
                    print(f"{out}\n----- end of {name} -----", flush=True)
    print(f"{'FAILED: ' + ', '.join(failed) if failed else 'All passed'} in {(time.perf_counter() - start) / 60:.1f} min")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
