"""Application folders, safe file names and disk helpers."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import uuid
from pathlib import Path

from tempestdl import APP_NAME

_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


def _root(variable: str) -> Path:
    override = os.environ.get("TEMPESTDL_HOME")
    if override:
        return Path(override)
    return Path(os.environ.get(variable) or Path.home()) / APP_NAME


def config_dir() -> Path:
    return _root("APPDATA")


def temp_dir() -> Path:
    return _root("LOCALAPPDATA") / "temp"


def resource(*parts: str) -> Path:
    """Path of a file shipped with the application."""
    base = Path(getattr(sys, "_MEIPASS", "")) / "tempestdl" if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)


def safe_name(name: str, limit: int = 120) -> str:
    """Make `name` usable as one Windows file or folder name."""
    name = _FORBIDDEN.sub("_", name)
    name = re.sub(r"\s+", " ", name).strip()[:limit].rstrip(" .")
    if not name:
        return "untitled"
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    return name


def expand(path: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(path.strip())))


def shorten(path: str | Path) -> str:
    """Show paths below the home folder with a leading ~."""
    try:
        return "~/" + Path(path).relative_to(Path.home()).as_posix()
    except ValueError:
        return str(path)


def free_space(path: Path) -> int | None:
    for candidate in (path, *path.parents):
        if candidate.exists():
            try:
                return shutil.disk_usage(candidate).free
            except OSError:
                return None
    return None


def publish_file(source: Path, target: Path) -> None:
    """Move a finished file into place; `target` never exists half written."""
    target.parent.mkdir(parents=True, exist_ok=True)
    staged = target.with_name(f".{uuid.uuid4().hex[:8]}{target.suffix}")
    try:
        shutil.move(source, staged)
        os.replace(staged, target)
    finally:
        staged.unlink(missing_ok=True)


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_suffix(".tmp")
    staged.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(staged, path)


def read_json(path: Path) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
