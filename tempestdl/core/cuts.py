"""Plans which files a cut produces. `parts` are the pieces that stay."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Iterable

from tempestdl.core.models import Job, JobOptions, Task, TaskKind, Track

AUDIO_SUFFIXES = (".mp3", ".m4a", ".flac", ".wav", ".opus", ".ogg")
VIDEO_SUFFIXES = (".mp4", ".mkv", ".webm", ".mov")
MIN_PART = 0.05  # seconds
MAX_PARTS = 100


def check_parts(parts: Any, duration: float) -> list[list[float]]:
    """Validate what the page sent. Returns [start, end] pairs inside the file."""
    checked = []
    for start, end in parts:
        start, end = float(start), float(end)
        if not (math.isfinite(start) and math.isfinite(end)):
            raise ValueError("A segment has no valid time")
        start, end = max(0.0, start), min(duration, end)
        if end - start >= MIN_PART:
            checked.append([round(start, 3), round(end, 3)])
    if not checked:
        raise ValueError("Nothing would be left of the file")
    if len(checked) > MAX_PARTS:
        raise ValueError(f"More than {MAX_PARTS} parts are not possible")
    return checked


def plan(source: Path, parts: list[list[float]], separate: bool, video: bool,
         options: JobOptions, taken: Iterable[str] = ()) -> Job:
    """A ready job that writes new files next to `source`, which stays as it is."""
    suffix = ".mp4" if video else source.suffix.lower()
    used = {name.lower() for name in taken}

    def free(names: Iterable[str]) -> str:
        for name in names:
            target = source.with_name(name + suffix)
            if str(target).lower() not in used and not target.exists():
                used.add(str(target).lower())
                return str(target)
        raise AssertionError("unreachable")

    def numbered(name: str) -> Iterable[str]:
        yield name
        number = 2
        while True:
            yield f"{name} ({number})"
            number += 1

    job = Job(str(source), "cut", options, title=source.stem, provider="file",
              folder=str(source.parent), resolved=True)
    if separate and len(parts) > 1:
        digits = len(str(len(parts)))
        pieces = [(f"{source.stem} (part {number:0{digits}})", [part])
                  for number, part in enumerate(parts, 1)]
    else:
        stem = re.sub(r" \(cut\)(?: \(\d+\))?$", "", source.stem)  # cutting a cut again
        pieces = [(f"{stem} (cut)", parts)]
    for number, (name, keep) in enumerate(pieces, 1):
        track = Track(source.stem, str(source), duration=sum(end - start for start, end in keep))
        if len(pieces) > 1:
            track.track_no, track.track_total = number, len(pieces)
        job.tasks.append(Task(TaskKind.CUT, track, free(numbered(name)), overwrite=False, keep=keep))
    if len(pieces) == 1:  # tells the cut apart from the original in the queue
        job.title = Path(job.tasks[0].target).stem
    return job
