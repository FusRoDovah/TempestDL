"""Thin wrapper around yt-dlp: options, progress accounting, throttling."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from tempestdl.core.control import Pacer, RateLimiter
from tempestdl.core.models import Task
from tempestdl.system import tools

log = logging.getLogger(__name__)

# YouTube blocks connections that ask for more than about 300 videos per hour.
# Short lists are not slowed down, long ones settle at about 260 per hour.
pacer = Pacer(burst=40, gap=14.0)


def _base_options() -> dict[str, Any]:
    runtimes = {name: {"path": path} for name in ("deno", "node") if (path := tools.find(name))}
    options: dict[str, Any] = {
        "quiet": True, "no_warnings": True, "noprogress": True, "logger": log,
        "socket_timeout": 20, "retries": 5, "fragment_retries": 5,
        "cachedir": False, "js_runtimes": runtimes or {"deno": {}},
    }
    if ffmpeg := tools.find("ffmpeg"):
        options["ffmpeg_location"] = ffmpeg
    return options


def extract(url: str, **options: Any) -> dict[str, Any]:
    """Read information about a URL without downloading media."""
    import yt_dlp
    pacer.count()
    with yt_dlp.YoutubeDL(_base_options() | options) as ydl:
        return ydl.sanitize_info(ydl.extract_info(url, download=False))


def download_file(file: dict[str, Any], target: Path, headers: dict[str, str] | None) -> None:
    """Download one additional file, such as a subtitle, that extract() has listed."""
    import yt_dlp
    target.unlink(missing_ok=True)  # may be left over from before a pause
    with yt_dlp.YoutubeDL(_base_options()) as ydl:
        ydl.dl(str(target), {"http_headers": headers or {}} | file, subtitle=True)


class _Progress:
    """Adds up the parts of a download (video and audio come separately)."""

    def __init__(self, task: Task, limiter: RateLimiter, share: float) -> None:
        self.task, self.limiter, self.share = task, limiter, share
        self.seen: dict[str, int] = {}
        self.sizes: dict[str, int] = {}

    def __call__(self, event: dict[str, Any]) -> None:
        task = self.task
        task.control.check()
        name = event.get("filename", "")
        done = int(event.get("downloaded_bytes") or 0)
        # The first event of a resumed file includes what was already on disk.
        fresh = max(0, done - self.seen[name]) if name in self.seen else 0
        self.seen[name] = max(done, self.seen.get(name, 0))
        size = event.get("total_bytes") or event.get("total_bytes_estimate") or 0
        self.sizes[name] = max(int(size), self.seen[name])

        formats = (event.get("info_dict") or {}).get("requested_formats") or []
        announced = sum(int(f.get("filesize") or f.get("filesize_approx") or 0) for f in formats)
        task.downloaded = sum(self.seen.values())
        task.total = max(announced, sum(self.sizes.values()))
        if task.total:
            task.progress = max(task.progress, self.share * task.downloaded / task.total)
        if fresh:
            task.meter.add(fresh)
            self.limiter.consume(fresh, task.control)


def download(url: str, task: Task, workdir: Path, limiter: RateLimiter, share: float,
             **options: Any) -> tuple[Path, dict[str, Any]]:
    """Download `url` into `workdir`; partial files there are resumed.

    `share` is the part of the task's progress bar that the transfer covers.
    """
    import yt_dlp
    workdir.mkdir(parents=True, exist_ok=True)
    stage, task.stage = task.stage, "Short break for YouTube"
    pacer.wait(task.control)
    task.stage = stage
    progress = _Progress(task, limiter, share)
    settings = _base_options() | {
        "outtmpl": str(workdir / "media.%(ext)s"),
        "continuedl": True, "noplaylist": True,
        # Small fixed blocks keep throttling smooth and pausing immediate.
        "buffersize": 128 * 1024, "noresizebuffer": True,
        "progress_hooks": [progress],
        "postprocessor_hooks": [lambda _event: task.control.check()],
    } | options
    with yt_dlp.YoutubeDL(settings) as ydl:
        info = ydl.extract_info(url, download=True)
        file = Path(info["requested_downloads"][0]["filepath"])
        return file, ydl.sanitize_info(info)
