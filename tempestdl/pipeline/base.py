"""Contract between the engine and the code that produces files.

A handler works in two phases. `transfer` runs inside a download slot;
`finish` (convert, tag, move) runs afterwards so it never blocks a slot.
Register new kinds of tasks in HANDLERS in `tempestdl/pipeline/registry.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from tempestdl.core.control import RateLimiter
from tempestdl.core.models import JobOptions, Task
from tempestdl.pipeline.beets_fixer import BeetsFixer


@dataclass
class Context:
    """Everything a handler may use for one task."""

    task: Task
    options: JobOptions
    provider: str
    workdir: Path
    limiter: RateLimiter
    beets: BeetsFixer


@dataclass
class Subtitle:
    file: Path
    language: str  # three letters as used in MP4 files, "und" if unknown
    name: str


@dataclass
class Transferred:
    file: Path
    info: dict[str, Any]
    subtitles: list[Subtitle] = field(default_factory=list)


class Handler(Protocol):
    def transfer(self, ctx: Context) -> Transferred: ...

    def finish(self, ctx: Context, media: Transferred) -> None: ...
