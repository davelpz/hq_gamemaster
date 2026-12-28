"""Shrink a source 3D model to a game-ready copy for the 3D board, and list it in web/models/models.json.

A model made with an image-to-3D tool (Dave uses Tripo) comes as a GLB of 50 to 150 MB with millions of
triangles. The board wants a few MB each. This runs gltf-transform (a Node.js tool) twice:

1. ``weld``: joins the vertices the model repeats at every seam, so the next step can work;
2. ``simplify --ratio R --error E``: cuts the triangles to about R of what they were (0.016 takes 1.9 million
   to about 30,000), never moving the surface more than E (a fraction of the model's size). The textures are kept.

Then the model is written where the board looks for it and its line is added to (or updated in) models.json:

    figure     web/models/<id>.glb              needs --height (squares, a hero is about 1)
    furniture  web/models/furniture/<id>.glb    needs --height; optional --repeat, --wall, --fill, --shrink
    board      web/models/board/<id>.glb        a fixed board piece (door, stairs, torch, ...)
    decor      web/models/decor/<id>.glb        dressing for empty rooms; needs --height; --wall if it hangs

Examples (run from the repo root; the source files live in data/, which git ignores)::

    .venv\\Scripts\\python scripts\\shrink_model.py "data\\orc 3d model.glb" orc --kind figure --height 1.05
    .venv\\Scripts\\python scripts\\shrink_model.py "data\\bookcase 3d model.glb" bookcase --kind furniture --height 1.25 --wall

gltf-transform is found as: --tool, the GLTF_TRANSFORM environment variable, ``gltf-transform`` on the PATH, or
else ``npx --yes @gltf-transform/cli`` (Node.js needed; npx downloads it the first time). Big models need more
memory than Node.js allows by default, so NODE_OPTIONS=--max-old-space-size=8192 is set for it.

How big a figure stands, and how a furniture model fits its squares, is explained in models.json's _comment.
After adding a model: reload the board (Ctrl+F5) and look at it next to the others; adjust --height by eye.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "web" / "models"
MANIFEST = MODELS / "models.json"
FOLDER = {"figure": "", "furniture": "furniture", "board": "board", "decor": "decor"}
SECTION = {"figure": "figures", "furniture": "furniture", "board": "board", "decor": "decor"}


def tool_command(tool: str | None) -> list[str]:
    """The command that runs gltf-transform here."""
    tool = tool or os.environ.get("GLTF_TRANSFORM") or shutil.which("gltf-transform")
    if tool:
        return [tool]
    npx = shutil.which("npx")
    if not npx:
        sys.exit("gltf-transform not found: install Node.js (for npx), or pass --tool path/to/gltf-transform")
    return [npx, "--yes", "@gltf-transform/cli"]


def target_path(kind: str, mid: str) -> Path:
    return MODELS / FOLDER[kind] / f"{mid}.glb"


def add_to_manifest(manifest: dict, kind: str, mid: str, entry: dict | None = None) -> dict:
    """``manifest`` with model ``mid`` listed under ``kind`` (an existing entry is replaced; order is kept)."""
    out = dict(manifest)
    if kind == "board":
        out["board"] = list(out["board"]) + ([] if mid in out["board"] else [mid])
    else:
        section = dict(out.get(SECTION[kind], {}))
        section[mid] = entry or {}
        out[SECTION[kind]] = section
    return out


def dump_manifest(manifest: dict) -> str:
    """models.json as written in the repo: one model per line, so a new model is a one-line change."""
    lines = ["{", f'  "_comment": {json.dumps(manifest["_comment"])},']
    for section in ("figures", "furniture", "decor"):
        if section not in manifest:
            continue
        items = list(manifest[section].items())
        lines.append(f'  "{section}": {{')
        for i, (k, v) in enumerate(items):
            entry = ", ".join(f'"{a}": {json.dumps(b)}' for a, b in v.items())
            lines.append(f'    "{k}": {{{entry}}}' + ("," if i < len(items) - 1 else ""))
        lines.append("  },")
    tail = [k for k in ("riggedScale", "rigged") if k in manifest]   # the rigged heroes: copied in by hand, not shrunk
    lines.append(f'  "board": {json.dumps(manifest["board"])}' + ("," if tail else ""))
    if "riggedScale" in manifest:
        lines.append(f'  "riggedScale": {json.dumps(manifest["riggedScale"])}' + ("," if "rigged" in manifest else ""))
    if "rigged" in manifest:
        items = list(manifest["rigged"].items())
        lines.append('  "rigged": {')
        for i, (k, v) in enumerate(items):
            entry = ", ".join(f'"{a}": {json.dumps(b)}' for a, b in v.items())
            lines.append(f'    "{k}": {{{entry}}}' + ("," if i < len(items) - 1 else ""))
        lines.append("  }")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("source", type=Path, help="the source GLB (in data/)")
    ap.add_argument("id", help="hero id, monster type, ally id, named monster (witch_lord), furniture type or board piece")
    ap.add_argument("--kind", choices=FOLDER, required=True)
    ap.add_argument("--height", type=float, help="figure or furniture: height in squares")
    ap.add_argument("--repeat", type=int, help="furniture: copies side by side")
    ap.add_argument("--wall", action="store_true", help="furniture: stands against the wall; decor: hangs on it")
    ap.add_argument("--fill", action="store_true", help="furniture: stretch to the whole footprint")
    ap.add_argument("--shrink", action="store_true", help="furniture: scale down evenly instead of pressing flat")
    ap.add_argument("--ratio", type=float, default=0.016, help="share of the triangles kept (default 0.016)")
    ap.add_argument("--error", type=float, default=0.0005, help="largest surface change allowed (default 0.0005)")
    ap.add_argument("--tool", help="path to gltf-transform")
    a = ap.parse_args()

    if not a.source.is_file():
        sys.exit(f"No such file: {a.source}")
    entry: dict = {}
    if a.kind != "board":
        if a.height is None:
            sys.exit(f"A {a.kind} needs --height (in squares)")
        entry["height"] = a.height
    if a.kind == "decor" and a.wall:
        entry["wall"] = True
    if a.kind == "furniture":
        if a.shrink:
            entry["shrink"] = True
        if a.repeat:
            entry["repeat"] = a.repeat
        for flag in ("wall", "fill"):
            if getattr(a, flag):
                entry[flag] = True

    gt = tool_command(a.tool)
    env = {**os.environ, "NODE_OPTIONS": "--max-old-space-size=8192"}
    out = target_path(a.kind, a.id)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        welded = Path(tmp) / "welded.glb"
        subprocess.run([*gt, "weld", str(a.source), str(welded)], check=True, env=env)
        subprocess.run([*gt, "simplify", str(welded), str(out), "--ratio", str(a.ratio), "--error", str(a.error)],
                       check=True, env=env)
    print(f"Wrote {out.relative_to(ROOT)} ({out.stat().st_size / 1e6:.1f} MB, from {a.source.stat().st_size / 1e6:.0f} MB)")

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    MANIFEST.write_text(dump_manifest(add_to_manifest(manifest, a.kind, a.id, entry)), encoding="utf-8", newline="\n")
    print(f"Listed it in {MANIFEST.relative_to(ROOT)}. Reload the board (Ctrl+F5) and check its size next to the others.")


if __name__ == "__main__":
    main()
