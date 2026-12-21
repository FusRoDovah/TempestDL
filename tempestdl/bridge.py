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
from tempestdl.core import cuts, paths, presenter
from tempestdl.core.engine import BLOCKED_NOTICE, Engine
from tempestdl.core.errors import DownloadFailure, describe
from tempestdl.core.models import Job, JobState
from tempestdl.core.settings import CHOICES, SettingsStore
from tempestdl.editor.media_server import MediaServer
from tempestdl.editor.session import Session
from tempestdl.sources import find_source, spotify_profile
from tempestdl.system import notifications, tools
from tempestdl.system.shared import Shared
from tempestdl.system.themes import Themes

log = logging.getLogger(__name__)
SHARE_EVERY = 3  # seconds between two updates of what TempestHome may show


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

    def __init__(self, engine: Engine, settings: SettingsStore, tray: notifications.Tray,
                 themes: Themes | None = None) -> None:
        self._engine = engine
        self._settings = settings
        self._tray = tray
        self._window: Any = None
        self._events: list[dict[str, str]] = []
        self._events_lock = threading.Lock()
        self._disk: dict[str, int | None] = {}
        self._disk_read = 0.0
        self._media = MediaServer()
        self._session: Session | None = None
        self._themes = themes or Themes()
        self._shared = Shared(self._themes.store.root)
        self._share_stop = threading.Event()

    def _attach(self, window: Any) -> None:
        self._window = window
        # Theme changes made in TempestHome or any other Tempest app show up at once.
        self._themes.watch(lambda: window.evaluate_js("window.tempestThemeChanged && window.tempestThemeChanged()"))
        threading.Thread(target=self._share_loop, daemon=True, name="share").start()

    def _share(self) -> None:
        try:
            items = self._engine.view(lambda jobs, _active, _batch: self._shared.items(jobs))
            self._shared.write(items, self._settings.get().home_share)
        except OSError:
            log.warning("The file for TempestHome could not be updated", exc_info=True)

    def _share_loop(self) -> None:
        while not self._share_stop.wait(SHARE_EVERY):
            self._share()

    def _close(self) -> None:
        self._share_stop.set()
        self._share()  # the last state, so Home does not show a download as still running
        self._themes.close()
        if self._session:
            self._session.close()
            self._session = None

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

    def _youtube_blocked(self) -> None:
        """Called by the engine when it paused the queue by itself."""
        self._push("error", f"Queue paused. {BLOCKED_NOTICE}")
        if self._settings.get().notifications:
            self._tray.notify(f"Queue paused. {BLOCKED_NOTICE}")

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
    def add(self, url: str, mode: str, front: bool) -> str:
        """Queue a link. A profile is not queued: the page lets the user choose playlists."""
        if spotify_profile.matches(url):
            return "profile"
        self._engine.add(url, "youtube" if mode == "youtube" else "music", bool(front))
        return "queued"

    @_reply
    def profile(self, url: str) -> dict[str, Any]:
        return spotify_profile.read(url)

    @_reply
    def add_playlists(self, items: list[list[str]], front: bool) -> None:
        chosen = [(str(url), str(title)) for url, title in items]
        for url, _ in chosen:
            find_source(url)  # all or nothing
        self._engine.add_playlists(chosen, bool(front))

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

    # Cut panel ----------------------------------------------------------

    def _open(self, file: Path) -> dict[str, Any]:
        self._close()
        self._session = Session(file, self._media, paths.temp_dir())
        return self._session.describe()

    def _opened(self) -> Session:
        if not self._session:
            raise DownloadFailure("No file is open")
        return self._session

    @_reply
    def cut_open_task(self, task_id: str) -> dict[str, Any]:
        file = self._engine.file_of(task_id)
        if not file:
            raise DownloadFailure("This file is not in the queue any more")
        return self._open(file)

    @_reply
    def cut_open_file(self) -> dict[str, Any] | None:
        import webview
        patterns = ";".join(f"*{s}" for s in cuts.AUDIO_SUFFIXES + cuts.VIDEO_SUFFIXES)
        start = paths.expand(self._settings.get().music_dir)
        chosen = self._window.create_file_dialog(
            webview.FileDialog.OPEN, directory=str(start) if start.is_dir() else "",
            file_types=(f"Audio and video ({patterns})",))
        return self._open(Path(chosen if isinstance(chosen, str) else chosen[0])) if chosen else None

    @_reply
    def cut_waveform(self) -> list[int]:
        return self._opened().waveform()

    @_reply
    def cut_preview(self) -> str:
        return self._opened().make_preview()

    @_reply
    def cut_preview_progress(self) -> float:
        return self._opened().preview_progress

    @_reply
    def cut_save(self, parts: list[list[float]], separate: bool) -> int:
        session = self._opened()
        checked = cuts.check_parts(parts, session.duration)
        job = self._engine.add_cut(session.file, checked, bool(separate), session.has_video)
        return len(job.tasks)

    @_reply
    def cut_close(self) -> None:
        self._close()

    # Settings and system ------------------------------------------------

    @_reply
    def set_setting(self, key: str, value: Any) -> dict[str, Any]:
        settings = self._settings.set(key, value)
        self._disk_read = 0.0
        if key == "home_share":
            self._share()  # switching off removes the shared file at once
        return asdict(settings)

    # Tempest themes, shared with every Tempest app ----------------------

    @_reply
    def theme_current(self) -> dict[str, Any]:
        return self._themes.current()

    @_reply
    def tempest_themes(self) -> dict[str, Any]:
        return self._themes.overview()

    @_reply
    def set_tempest_theme(self, theme: str | None) -> dict[str, Any]:
        """DL's own theme, or None to follow the global Tempest theme."""
        return self._themes.choose(theme)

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
