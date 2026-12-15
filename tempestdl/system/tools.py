"""Locates the external programs the pipeline depends on."""

from __future__ import annotations

import shutil
import sys
from functools import cache
from pathlib import Path


@cache
def find(name: str) -> str | None:
    """Look in a `bin` folder next to the application first, then on PATH."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parents[2]
    bundled = base / "bin" / f"{name}.exe"
    return str(bundled) if bundled.is_file() else shutil.which(name)


def problems() -> list[str]:
    """Missing programs, as messages for the user."""
    found = []
    if not (find("ffmpeg") and find("ffprobe")):
        found.append("FFmpeg is missing from the bin folder. Please unpack TempestDL again "
                     "completely. Downloads will fail without it.")
    if not (find("deno") or find("node")):
        found.append("Deno is missing from the bin folder. Some YouTube downloads will fail "
                     "without it.")
    return found
