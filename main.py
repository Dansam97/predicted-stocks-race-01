"""Sandbox entrypoint: hand the bind receipt to the scorer.

The live bot runs outside the sandbox (python/bot.py); this program only
copies PREDICTED.json from the repository root to the output directory.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys


def main() -> int:
    source_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(source_dir / "PREDICTED.json", output_dir / "PREDICTED.json")
    except OSError as exc:
        print(f"bind receipt copy failed: {exc}", file=sys.stderr)
        return 1
    print("PREDICTED.json copied to output")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
