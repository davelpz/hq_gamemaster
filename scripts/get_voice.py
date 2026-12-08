"""Download the Kokoro model files the server voice needs (hqgm/tts.py) into data/tts/. Run it once.

    .venv\\Scripts\\pip install -e ".[voice]"
    .venv\\Scripts\\python scripts\\get_voice.py

About 350 MB from the kokoro-onnx releases on GitHub (Apache-2.0 model). A file already there is kept, so
running it again only fetches what is missing. Restart the server afterwards: it says "server voice ready".
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hqgm.tts import MODEL_DIR, MODEL_FILE, VOICES_FILE  # noqa: E402  (after the path fix above)

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


def fetch(name: str) -> None:
    dest = MODEL_DIR / name
    if dest.is_file() and dest.stat().st_size > 0:
        print(f"{name}: already there")
        return
    tmp = dest.with_suffix(".part")
    print(f"{name}: downloading ...", flush=True)

    def progress(blocks: int, size: int, total: int) -> None:
        if total > 0:
            print(f"\r  {min(100, blocks * size * 100 // total)}%", end="", flush=True)

    urllib.request.urlretrieve(BASE + name, tmp, progress)
    tmp.replace(dest)
    print(f"\r  done, {dest.stat().st_size >> 20} MB")


def main() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name in (MODEL_FILE, VOICES_FILE):
        fetch(name)
    print(f"Model files are in {MODEL_DIR}. Restart the server to use the voice.")


if __name__ == "__main__":
    main()
