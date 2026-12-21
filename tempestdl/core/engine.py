"""The download queue: ordering, slots, retries, pause and persistence."""

from __future__ import annotations

import logging
import queue
import shutil
import threading
from pathlib import Path
from typing import Any, Callable

from yt_dlp.utils import DownloadCancelled

from tempestdl.core import cuts, paths, planner
from tempestdl.core.control import Cancelled, Control, RateLimiter
from tempestdl.core.errors import BLOCKED, DownloadFailure, describe
from tempestdl.core.models import Job, JobState, Task, TaskState, now_iso
from tempestdl.core.settings import Settings, SettingsStore
from tempestdl.pipeline import folder_cover
from tempestdl.pipeline.base import Context, Transferred
from tempestdl.pipeline.beets_fixer import BeetsFixer
from tempestdl.pipeline.registry import HANDLERS
from tempestdl.sources import find_source

log = logging.getLogger(__name__)

ATTEMPTS = 3
RESOLVERS = 4  # links read at the same time
BLOCKED_NOTICE = ("YouTube is limiting your connection after many downloads. "
                  "Wait a few hours, then resume.")
FINISHERS = 2  # conversions and tag fixes running next to the downloads


class Engine:
    """All public methods are thread-safe."""

    def __init__(self, settings: SettingsStore, queue_file: Path, temp: Path,
                 on_settled: Callable[[Job], None] = lambda job: None,
                 on_blocked: Callable[[], None] = lambda: None) -> None:
        self._settings = settings
        self._file = queue_file
        self._temp = temp
        self._on_settled = on_settled
        self._on_blocked = on_blocked
        self._lock = threading.RLock()
        self._active: set[str] = set()     # tasks holding a download slot
        self._resolving: set[str] = set()  # jobs whose URL is being read
        self._resolve_gate = threading.Semaphore(RESOLVERS)
        self._finish_queue: queue.Queue[tuple[Job, Task, Context, Transferred]] = queue.Queue()
        self._limiter = RateLimiter(settings.get().rate_bytes)
        self._limit = settings.get().max_parallel
        self._beets = BeetsFixer()
        self._dirty = threading.Event()
        self._closing = False
        self.jobs: list[Job] = []
        self._restore()
        self._batch = max((job.batch for job in self.jobs), default=0)
        settings.subscribe(self._apply_settings)
        for index in range(FINISHERS):
            self._spawn(self._finish_loop, name=f"finish-{index}")
        self._spawn(self._save_loop, name="save")

    # Queue operations ---------------------------------------------------

    def add(self, url: str, mode: str, front: bool = False, title: str = "") -> Job:
        """`title` is only shown until the link has been read."""
        source = find_source(url.strip())
        if source.name == "spotify":
            mode = "music"  # there is no video to get
        job = Job(url.strip(), mode, planner.freeze(self._settings.get()), provider=source.name,
                  title=title)
        with self._lock:
            self._join_batch(job)
            self.jobs.insert(0 if front else len(self.jobs), job)
            self._resolve(job)
        return job

    def add_playlists(self, items: list[tuple[str, str]], front: bool) -> None:
        """Queue many (url, title) at once, in the given order."""
        with self._lock:
            for url, title in reversed(items) if front else items:
                self.add(url, "music", front, title)

    def add_cut(self, source: Path, parts: list[list[float]], separate: bool, video: bool) -> Job:
        """Cuts go first: the user is waiting for them and they need no download."""
        with self._lock:
            taken = [task.target for job in self.jobs for task in job.tasks
                     if task.state is not TaskState.DONE]
            job = cuts.plan(source, parts, separate, video,
                            planner.freeze(self._settings.get()), taken)
            self._join_batch(job)
            self.jobs.insert(0, job)
            self._changed()
        return job

    def file_of(self, task_id: str) -> Path | None:
        """The finished file of a task."""
        with self._lock:
            return next((Path(task.target) for job in self.jobs for task in job.tasks
                         if task.id == task_id and task.state is TaskState.DONE), None)

    def pause(self, job_id: str) -> None:
        with self._lock:
            job = self._job(job_id)
            if job and not job.settled:
                job.paused = True
                for task in job.tasks:
                    if task.state is TaskState.RUNNING:
                        task.control.pause()
                self._changed()

    def resume(self, job_id: str) -> None:
        with self._lock:
            job = self._job(job_id)
            if job and job.paused:
                job.paused, job.notice = False, ""
                if not job.resolved:
                    self._resolve(job)
                self._changed()

    def retry(self, job_id: str) -> None:
        with self._lock:
            job = self._job(job_id)
            if not job or job.state is not JobState.FAILED:
                return
            self._join_batch(job)
            job.paused = job.announced = False
            job.notice = ""
            if not job.resolved:
                self._resolve(job)
            for task in job.tasks:
                if task.state is TaskState.FAILED:
                    task.state, task.error, task.error_kind = TaskState.QUEUED, "", ""
                    task.match_url = task.match_label = ""  # the match itself may have been the problem
            self._changed()

    def remove(self, job_id: str) -> None:
        with self._lock:
            job = self._job(job_id)
            if not job:
                return
            self.jobs.remove(job)
            for task in job.tasks:
                if task.state is TaskState.RUNNING:
                    task.control.cancel()  # its thread cleans up
                else:
                    self._discard(task)
            self._changed()

    def pause_all(self) -> None:
        with self._lock:
            for job in self.jobs:
                self.pause(job.id)

    def resume_all(self) -> None:
        with self._lock:
            for job in self.jobs:
                self.resume(job.id)

    def clear_finished(self) -> int:
        with self._lock:
            done = [job for job in self.jobs if job.state is JobState.DONE]
            self.jobs = [job for job in self.jobs if job not in done]
            self._changed()
            return len(done)

    def view(self, render: Callable[[list[Job], int, int], Any]) -> Any:
        """Call `render(jobs, active slots, batch)` while the queue stands still."""
        with self._lock:
            return render(self.jobs, len(self._active), self._batch)

    def shutdown(self, timeout: float = 4.0) -> None:
        """Stop all work, keep partial files and save the queue."""
        with self._lock:
            self._closing = True
            self.pause_all()
            threads = [t for t in threading.enumerate() if t.name.startswith("task-")]
        for thread in threads:
            thread.join(timeout / max(1, len(threads)))
        self._save()

    # Internals ----------------------------------------------------------

    @staticmethod
    def _spawn(target: Callable[..., None], *args: Any, name: str) -> None:
        threading.Thread(target=target, args=args, name=name, daemon=True).start()

    def _job(self, job_id: str) -> Job | None:
        return next((job for job in self.jobs if job.id == job_id), None)

    def _apply_settings(self, settings: Settings) -> None:
        self._limiter.set_rate(settings.rate_bytes)
        with self._lock:
            self._limit = settings.max_parallel
            self._pump()

    def _join_batch(self, job: Job) -> None:
        """Totals cover everything queued since the engine was last idle."""
        if all(other.settled for other in self.jobs):
            self._batch += 1
        job.batch = self._batch

    def _changed(self) -> None:
        self._dirty.set()
        self._pump()

    def _pump(self) -> None:
        """Fill free download slots in queue order."""
        for job in self.jobs:
            if self._closing or job.paused or not job.resolved:
                continue
            for task in job.tasks:
                if len(self._active) >= self._limit:
                    return
                if task.state is TaskState.QUEUED:
                    task.state, task.stage, task.control = TaskState.RUNNING, "Starting", Control()
                    self._active.add(task.id)
                    self._spawn(self._transfer, job, task, name=f"task-{task.id}")

    def _resolve(self, job: Job) -> None:
        job.error = job.error_kind = ""
        if job.id not in self._resolving:
            self._resolving.add(job.id)
            self._spawn(self._resolve_worker, job, name=f"resolve-{job.id}")

    def _resolve_worker(self, job: Job) -> None:
        failure = None
        found = None
        try:
            with self._resolve_gate:
                if job not in self.jobs:  # removed while it was waiting
                    self._resolving.discard(job.id)
                    return
                found = find_source(job.url).resolve(job.url)
        except Exception as exc:
            log.warning("Could not resolve %s", job.url, exc_info=True)
            failure = describe(exc)
        with self._lock:
            self._resolving.discard(job.id)
            if found:
                planner.plan(job, found)
                job.resolved = True
            elif failure and failure.kind == BLOCKED:
                self._hold()
            elif failure:
                job.error, job.error_kind = str(failure), failure.kind
            self._announce(job)
            self._changed()

    def _transfer(self, job: Job, task: Task) -> None:
        """First phase of a task, runs while it holds a slot."""
        handed_over = False
        try:
            if not task.overwrite and Path(task.target).exists():
                self._settle(job, task, note="Already downloaded")
                return
            ctx = Context(task, job.options, job.provider, self._temp / task.id,
                          self._limiter, self._beets)
            media = self._with_retries(task, lambda: HANDLERS[task.kind].transfer(ctx))
            task.control.check()
            task.stage = "Waiting to finish"
            self._finish_queue.put((job, task, ctx, media))
            handed_over = True
        except BaseException as exc:
            self._stopped(job, task, exc)
        finally:
            with self._lock:
                self._active.discard(task.id)
                task.meter.reset()
                if handed_over or not self._closing:
                    self._changed()

    def _finish_loop(self) -> None:
        while True:
            job, task, ctx, media = self._finish_queue.get()
            try:
                task.control.check()
                HANDLERS[task.kind].finish(ctx, media)
                self._settle(job, task, note=task.note)
            except BaseException as exc:
                self._stopped(job, task, exc)

    @staticmethod
    def _with_retries(task: Task, action: Callable[[], Transferred]) -> Transferred:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return action()
            except DownloadCancelled:
                raise
            except Exception as exc:
                failure = describe(exc)
                if not failure.retryable or attempt == ATTEMPTS:
                    raise
                log.info("Attempt %d for %s failed: %s", attempt, task.track.label, exc)
                task.stage = "Retrying"
                task.meter.reset()
                task.control.sleep(3.0 * attempt)
        raise AssertionError("unreachable")

    def _settle(self, job: Job, task: Task, note: str) -> None:
        self._discard(task)
        with self._lock:
            task.state, task.stage, task.note, task.progress = TaskState.DONE, "", note, 1.0
            self._picture_folder(job, task)
            self._announce(job)
            self._changed()

    def _hold(self) -> None:
        """YouTube blocks this connection: pause everything instead of failing song by song."""
        waiting = [job for job in self.jobs
                   if job.mode != "cut" and not job.paused and not job.settled]
        for job in waiting:
            job.paused, job.notice = True, BLOCKED_NOTICE
            for task in job.tasks:
                if task.id in self._active:  # what is already downloaded may be finished
                    task.control.pause()
        if waiting:
            log.warning("YouTube limits this connection, paused %d jobs", len(waiting))
            self._on_blocked()

    def _stopped(self, job: Job, task: Task, exc: BaseException) -> None:
        """A task ended early: paused, cancelled or failed."""
        with self._lock:
            task.stage = ""
            if isinstance(exc, Cancelled):
                self._discard(task)
            elif isinstance(exc, DownloadCancelled):
                task.state = TaskState.QUEUED
            elif describe(exc).kind == BLOCKED:
                task.state = TaskState.QUEUED
                self._hold()
            else:
                failure: DownloadFailure = describe(exc)
                log.warning("%s failed", task.track.label, exc_info=exc)
                task.state = TaskState.FAILED
                task.error, task.error_kind = str(failure), failure.kind
                self._announce(job)
            self._changed()

    def _announce(self, job: Job) -> None:
        if job.settled and not job.announced and job in self.jobs:
            job.announced = True
            job.settled_at = now_iso()
            self._on_settled(job)

    def _picture_folder(self, job: Job, task: Task) -> None:
        """Set the folder picture as soon as the first file is in the folder."""
        options = job.options
        # Only folders made for this playlist, never the music folder itself.
        if not (job.is_playlist and job.cover_url and options.playlist_folder
                and options.folder_cover):
            return
        folder = Path(task.target).parent
        if not any(other is not task and other.state is TaskState.DONE
                   and Path(other.target).parent == folder for other in job.tasks):
            self._spawn(folder_cover.apply, [folder], job.cover_url, name="folder-cover")

    def _discard(self, task: Task) -> None:
        shutil.rmtree(self._temp / task.id, ignore_errors=True)

    # Persistence --------------------------------------------------------

    def _restore(self) -> None:
        stored = paths.read_json(self._file)
        for data in stored if isinstance(stored, list) else ():
            try:
                job = Job.from_dict(data)
            except (KeyError, TypeError, ValueError):
                log.warning("Dropped an unreadable queue entry")
                continue
            # Nothing starts by itself after a restart.
            job.paused = not job.settled
            self.jobs.append(job)
        known = {task.id for job in self.jobs for task in job.tasks}
        if self._temp.is_dir():
            for folder in self._temp.iterdir():
                if folder.name not in known:
                    shutil.rmtree(folder, ignore_errors=True)

    def _save_loop(self) -> None:
        wait = threading.Event()
        while True:
            self._dirty.wait()
            wait.wait(1.5)  # collect bursts of changes
            self._save()

    def _save(self) -> None:
        with self._lock:
            self._dirty.clear()
            data = [job.to_dict() for job in self.jobs]
            try:
                paths.write_json(self._file, data)
            except OSError:
                log.exception("Queue could not be saved")
