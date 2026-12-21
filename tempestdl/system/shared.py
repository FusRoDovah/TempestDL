"""What TempestDL shares with TempestHome: its recent downloads and how far they are.

TempestHome never looks into DL's queue. Instead DL keeps a small file in the shared Tempest folder up
to date, which Home only reads (the activity contract of TempestHome):

    %APPDATA%\\Tempest\\activity\\tempestdl.json
    {"activityFile": 1, "app": "tempestdl", "updatedAt": "…Z",
     "items": [{"kind": "download", "title": "…", "subtitle": "Downloading · 3 of 12", "progress": 0.25,
                "at": "…Z", "path": "C:\\\\Users\\\\…\\\\Music\\\\TempestDL\\\\Album"}]}

The file stays on this computer. "Share with TempestHome" in the settings switches it off and removes
it. DL works the same without TempestHome.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from tempestdl.core.models import Job, JobState, TaskState, now_iso

log = logging.getLogger(__name__)
APP_ID = "tempestdl"
MOST = 30
WORDS = {JobState.RESOLVING: "Reading the link", JobState.QUEUED: "Waiting", JobState.RUNNING: "Downloading",
         JobState.PAUSED: "Paused", JobState.FAILED: "Failed", JobState.DONE: "Done"}


def _path(job: Job) -> str:
    """The folder of a playlist or album, or the file of a single download, once there is something."""
    made = [Path(t.target) for t in job.tasks if t.state is TaskState.DONE and t.target]
    if not made:
        return ""
    if len(job.tasks) > 1 or job.is_playlist:
        folder = Path(job.folder) if job.folder else made[0].parent
        return str(folder)
    return str(made[0])


def item(job: Job) -> dict[str, Any]:
    state = job.state
    total = len(job.tasks)
    done = sum(t.state is TaskState.DONE for t in job.tasks)
    if state is JobState.DONE:
        subtitle = f"Done · {total} files" if total > 1 else "Done"
    elif state is JobState.FAILED:
        subtitle = f"Failed · {done} of {total}" if total > 1 and done else "Failed"
    else:
        subtitle = WORDS[state] + (f" · {done} of {total}" if total > 1 else "")
    counted = [t for t in job.tasks if t.state is not TaskState.FAILED] or job.tasks
    progress = sum(t.progress for t in counted) / len(counted) if counted else 0.0
    return {"kind": "download", "title": (job.title or job.url)[:300], "subtitle": subtitle,
            "progress": 1.0 if state is JobState.DONE else round(max(0.0, min(1.0, progress)), 3),
            "at": job.settled_at or job.added_at, "path": _path(job)}


class Shared:
    def __init__(self, root: Path) -> None:
        self.file = Path(root) / "activity" / f"{APP_ID}.json"
        self._last: str | None = None

    def items(self, jobs: list[Job]) -> list[dict[str, Any]]:
        found = [item(job) for job in jobs]
        found.sort(key=lambda i: i["at"], reverse=True)
        return found[:MOST]

    def write(self, items: list[dict[str, Any]], on: bool) -> bool:
        """Brings the shared file up to date. True when it was written or removed."""
        if not on:
            self._last = None
            if self.file.exists():
                self.file.unlink(missing_ok=True)
                return True
            return False
        text = json.dumps(items, ensure_ascii=False, sort_keys=True)
        if text == self._last and self.file.exists():
            return False
        data = {"activityFile": 1, "app": APP_ID, "updatedAt": now_iso(), "items": items}
        self.file.parent.mkdir(parents=True, exist_ok=True)
        part = self.file.with_name(f".{self.file.name}.{os.getpid()}.tmp")
        part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(part, self.file)
        self._last = text
        return True
