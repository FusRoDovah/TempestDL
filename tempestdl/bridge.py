"""The functions the user interface can call (window.pywebview.api.*)."""

from __future__ import annotations

import functools
import logging
import os
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from tempestdl import __version__
from tempestdl.core import paths, presenter
from tempestdl.core.engine import Engine
from tempestdl.core.errors import describe
from tempestdl.core.models import Job, JobState
from tempestdl.core.settings import CHOICES, SettingsStore
from tempestdl.system import notifications, tools

log = logging.getLogger(__name__)


def _reply(method: Callable[..., Any]) -> Callable[..., dict[str, Any]]:
    """Give every call the same answer: {ok, data} or {ok, error}."""
    @functools.wraps(method)
    def wrapper(*args: Any) -> dict[str, Any]:
        try:
            return {"ok": True, "data": method(*args)}
        except Exception as exc:
            log.info("%s failed", method.__name__, exc_info=True)
            return {"ok": False, "error": str(describe(exc))}
    return wrapper


class Bridge:
    # pywebview exposes every public attribute, so the rest is private.

    def __init__(self, engine: Engine, settings: SettingsStore, tray: notifications.Tray) -> None:
        self._engine = engine
        self._settings = settings
        self._tray = tray
        self._window: Any = None
        self._events: list[dict[str, str]] = []
        self._events_lock = threading.Lock()
        self._disk: dict[str, int | None] = {}
        self._disk_read = 0.0

    def _attach(self, window: Any) -> None:
        self._window = window

    def _push(self, kind: str, text: str) -> None:
        with self._events_lock:
            self._events.append({"kind": kind, "text": text})

    def _job_settled(self, job: Job) -> None:
        """Called by the engine when a job is finished or has failed."""
        name = job.title or job.url
        settings = self._settings.get()
        if job.state is JobState.DONE:
            kind = "success"
            text = f'"{name}" saved ({len(job.tasks)} files)' if len(job.tasks) > 1 \
                else f'"{name}" saved'
        else:
            kind = "error"
            failed = sum(bool(task.error) for task in job.tasks)
            text = f'"{name}": {failed} of {len(job.tasks)} failed' if len(job.tasks) > 1 \
                else f'"{name}" failed'
        if kind == "error" or settings.notifications:
            self._push(kind, text)
        if settings.notifications:
            notifications.play(settings.notif_sound)
            self._tray.notify(text)

    # Reading ------------------------------------------------------------

    @_reply
    def boot(self) -> dict[str, Any]:
        return {"version": __version__, "choices": CHOICES, "problems": tools.problems(),
                "settings": asdict(self._settings.get())}

    @_reply
    def snapshot(self, expanded: list[str]) -> dict[str, Any]:
        data = self._engine.view(lambda jobs, active, batch: presenter.snapshot(
            jobs, active, batch, set(expanded)))
        with self._events_lock:
            data["events"], self._events = self._events, []
        data["disk"] = self._free_space()
        return data

    def _free_space(self) -> dict[str, int | None]:
        if time.monotonic() - self._disk_read > 5:
            settings = self._settings.get()
            self._disk = {key: paths.free_space(paths.expand(getattr(settings, key)))
                          for key in ("music_dir", "video_dir")}
            self._disk_read = time.monotonic()
        return self._disk

    # Queue --------------------------------------------------------------

    @_reply
    def add(self, url: str, mode: str, front: bool) -> None:
        self._engine.add(url, "youtube" if mode == "youtube" else "music", bool(front))

    @_reply
    def pause(self, job_id: str) -> None:
        self._engine.pause(job_id)

    @_reply
    def resume(self, job_id: str) -> None:
        self._engine.resume(job_id)

    @_reply
    def retry(self, job_id: str) -> None:
        self._engine.retry(job_id)

    @_reply
    def remove(self, job_id: str) -> None:
        self._engine.remove(job_id)

    @_reply
    def pause_all(self) -> None:
        self._engine.pause_all()

    @_reply
    def resume_all(self) -> None:
        self._engine.resume_all()

    @_reply
    def clear_finished(self) -> int:
        return self._engine.clear_finished()

    # Settings and system ------------------------------------------------

    @_reply
    def set_setting(self, key: str, value: Any) -> dict[str, Any]:
        settings = self._settings.set(key, value)
        self._disk_read = 0.0
        return asdict(settings)

    @_reply
    def choose_folder(self, key: str) -> dict[str, Any] | None:
        import webview
        if key not in ("music_dir", "video_dir"):
            raise ValueError("Unknown folder")
        start = paths.expand(getattr(self._settings.get(), key))
        while not start.is_dir() and start != start.parent:
            start = start.parent
        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=str(start))
        if not chosen:
            return None
        folder = chosen if isinstance(chosen, str) else chosen[0]
        self._disk_read = 0.0
        return asdict(self._settings.set(key, paths.shorten(folder)))

    @_reply
    def open_folder(self, job_id: str) -> None:
        folder = self._engine.view(lambda jobs, *_: next(
            (job.folder for job in jobs if job.id == job_id), None))
        if not folder or not Path(folder).is_dir():
            raise FileNotFoundError("This folder does not exist any more")
        os.startfile(folder)

    @_reply
    def test_alert(self) -> None:
        sound = self._settings.get().notif_sound
        self._push("success", f"This is how a finished download looks · Sound: {sound}")
        notifications.play(sound)
        self._tray.notify("This is how a finished download looks")
