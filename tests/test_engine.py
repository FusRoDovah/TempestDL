"""Queue behaviour with fake sources and handlers, without network."""

import threading
import time
from pathlib import Path

import pytest

from tempestdl.core import engine as engine_module
from tempestdl.core import presenter
from tempestdl.core.control import Control, Pacer, Paused, RateLimiter
from tempestdl.core.engine import Engine
from tempestdl.core.errors import DownloadFailure
from tempestdl.core.models import Collection, JobState, TaskKind, Track
from tempestdl.core.settings import SettingsStore
from tempestdl.pipeline.base import Transferred


def wait_for(condition, timeout=8):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("condition not met in time")


class FakeSource:
    name = "spotify"

    def resolve(self, url):
        if "bad" in url:
            raise DownloadFailure("nothing here")
        count = int(url.rsplit("/", 1)[-1])
        return Collection(url, [Track(f"{url[0]}{i}", url, duration=10) for i in range(count)],
                          count > 1, self.name, "cover")


class FakeHandler:
    def __init__(self):
        self.gate = threading.Event()
        self.started, self.fail, self.pictures = [], {}, []
        self.running = self.peak = 0
        self.lock = threading.Lock()

    def transfer(self, ctx):
        title = ctx.task.track.title
        with self.lock:
            self.started.append(title)
            self.running += 1
            self.peak = max(self.peak, self.running)
        try:
            ctx.workdir.mkdir(parents=True, exist_ok=True)
            (ctx.workdir / "part").touch()
            if self.fail.get(title):
                raise self.fail[title]
            while not self.gate.is_set():
                ctx.task.control.sleep(0.01)
            return Transferred(ctx.workdir / "part", {})
        finally:
            with self.lock:
                self.running -= 1

    def finish(self, ctx, media):
        Path(ctx.task.target).parent.mkdir(parents=True, exist_ok=True)
        Path(ctx.task.target).touch()


@pytest.fixture
def setup(tmp_path, monkeypatch):
    handler = FakeHandler()
    monkeypatch.setattr(engine_module, "find_source", lambda url: FakeSource())
    monkeypatch.setattr(engine_module, "HANDLERS", {TaskKind.SPOTIFY_TRACK: handler})
    settings = SettingsStore(tmp_path / "settings.json")
    settings.set("music_dir", str(tmp_path / "music"))
    settings.set("max_parallel", 2)
    settled = []
    monkeypatch.setattr(engine_module.folder_cover, "apply",
                        lambda folders, url: handler.pictures.extend(folders))

    def build():
        return Engine(settings, tmp_path / "queue.json", tmp_path / "temp", settled.append)

    return build, handler, settings, settled, tmp_path


def test_limit_and_completion(setup):
    build, handler, settings, settled, tmp = setup
    engine = build()
    job = engine.add("a/5", "music")
    wait_for(lambda: len(handler.started) == 2)
    time.sleep(0.05)
    assert handler.peak == 2
    settings.set("max_parallel", 3)
    wait_for(lambda: handler.running == 3)
    handler.gate.set()
    wait_for(lambda: job.state is JobState.DONE)
    assert settled == [job] and handler.peak == 3
    assert len(list((tmp / "music").rglob("*.flac"))) == 5
    assert not any((tmp / "temp").iterdir())


def test_queue_next_gets_the_next_free_slots(setup):
    build, handler, *_ = setup
    engine = build()
    engine.add("a/4", "music")
    wait_for(lambda: len(handler.started) == 2)
    urgent = engine.add("b/1", "music", front=True)
    wait_for(lambda: urgent.resolved)
    handler.gate.set()
    wait_for(lambda: len(handler.started) == 5)
    assert "b0" in handler.started[2:4]


def test_pause_resume_keeps_partial_files(setup):
    build, handler, _, _, tmp = setup
    engine = build()
    job = engine.add("a/1", "music")
    wait_for(lambda: handler.running == 1)
    engine.pause_all()
    wait_for(lambda: handler.running == 0)
    assert job.state is JobState.PAUSED
    assert (tmp / "temp" / job.tasks[0].id / "part").exists()
    handler.gate.set()
    engine.resume_all()
    wait_for(lambda: job.state is JobState.DONE)


def test_quick_pause_and_resume_does_not_lose_the_task(setup):
    build, handler, *_ = setup
    engine = build()
    job = engine.add("a/2", "music")
    wait_for(lambda: handler.running == 2)
    for _ in range(5):
        engine.pause(job.id)
        engine.resume(job.id)
    handler.gate.set()
    wait_for(lambda: job.state is JobState.DONE)


def test_cancel_discards_partial_files(setup):
    build, handler, _, settled, tmp = setup
    engine = build()
    job = engine.add("a/3", "music")
    wait_for(lambda: handler.running == 2)
    engine.remove(job.id)
    wait_for(lambda: handler.running == 0)
    wait_for(lambda: not any((tmp / "temp").iterdir()))
    assert engine.jobs == [] and settled == []


def test_failure_and_retry(setup):
    build, handler, _, settled, _ = setup
    engine = build()
    handler.gate.set()
    handler.fail["a1"] = DownloadFailure("broken")
    job = engine.add("a/3", "music")
    wait_for(lambda: job.state is JobState.FAILED)
    assert [bool(task.error) for task in job.tasks] == [False, True, False]
    handler.fail.clear()
    engine.retry(job.id)
    wait_for(lambda: job.state is JobState.DONE)
    assert handler.started.count("a0") == 1 and handler.started.count("a1") == 2
    assert len(settled) == 2


def test_unreadable_link_fails_and_can_be_retried(setup):
    build, *_ = setup
    engine = build()
    job = engine.add("bad", "music")
    wait_for(lambda: job.state is JobState.FAILED)
    assert job.error == "nothing here"
    engine.retry(job.id)
    wait_for(lambda: job.state is JobState.FAILED)


def test_existing_files_are_skipped_unless_overwritten(setup):
    build, handler, settings, *_ = setup
    engine = build()
    handler.gate.set()
    for overwrite, runs in ((False, 1), (False, 1), (True, 2)):
        settings.set("music_overwrite", overwrite)
        job = engine.add("a/1", "music")
        wait_for(lambda: job.state is JobState.DONE)
        assert len(handler.started) == runs


def test_restart_restores_the_queue_paused(setup):
    build, handler, *_ = setup
    engine = build()
    job = engine.add("a/3", "music")
    wait_for(lambda: handler.running == 2)
    engine.shutdown()
    again = build()
    assert [j.state for j in again.jobs] == [JobState.PAUSED]
    assert again.jobs[0].tasks[0].track == job.tasks[0].track
    handler.gate.set()
    again.resume(job.id)
    wait_for(lambda: again.jobs[0].state is JobState.DONE)


def test_snapshot_states(setup):
    build, handler, *_ = setup
    engine = build()

    def view(*expanded):
        return engine.view(lambda *args: presenter.snapshot(*args, set(expanded)))

    assert view()["state"] == "idle"
    job = engine.add("a/2", "music")
    wait_for(lambda: handler.running == 2)
    data = view(job.id)
    assert data["state"] == "downloading" and len(data["jobs"][0]["streams"]) == 2
    assert view()["jobs"][0]["streams"] is None
    engine.pause_all()
    assert view()["state"] == "paused"
    handler.gate.set()
    engine.resume_all()
    wait_for(lambda: view()["state"] == "complete")
    assert view()["total"]["progress"] == 1.0
    assert engine.clear_finished() == 1 and view()["state"] == "idle"


def test_rate_limit_is_shared():
    limiter = RateLimiter(1_000_000)

    def stream():
        for _ in range(5):
            limiter.consume(50_000, Control())

    threads = [threading.Thread(target=stream) for _ in range(2)]
    begin = time.monotonic()
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert 0.45 < time.monotonic() - begin < 0.8


@pytest.mark.parametrize("url, changes, expected", [
    ("a/3", {}, 1), ("a/1", {}, 0), ("a/3", {"playlist_folder": False}, 0),
    ("a/3", {"folder_cover": False}, 0),
])
def test_only_playlist_folders_get_a_picture(setup, url, changes, expected):
    build, handler, settings, _, tmp = setup
    for key, value in changes.items():
        settings.set(key, value)
    handler.gate.set()
    job = build().add(url, "music")
    wait_for(lambda: job.state is JobState.DONE)
    time.sleep(0.05)
    assert len(handler.pictures) == expected
    assert tmp / "music" not in handler.pictures


def test_many_playlists_keep_their_order_and_are_read_a_few_at_a_time(setup, monkeypatch):
    build, handler, *_ = setup
    handler.gate.set()
    running, peak, lock = [0], [0], threading.Lock()

    class SlowSource(FakeSource):
        def resolve(self, url):
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
            time.sleep(0.02)
            with lock:
                running[0] -= 1
            return super().resolve(url)

    monkeypatch.setattr(engine_module, "find_source", lambda url: SlowSource())
    engine = build()
    engine.add("z/1", "music")
    engine.add_playlists([(f"{name}/1", name.upper()) for name in "abcdefghij"], front=True)
    assert [job.url[0] for job in engine.jobs] == list("abcdefghijz")
    assert engine.jobs[9].title == "J"
    wait_for(lambda: all(job.state is JobState.DONE for job in engine.jobs))
    assert peak[0] <= engine_module.RESOLVERS


def test_a_block_pauses_the_queue_instead_of_failing_it(setup):
    build, handler, *_, tmp = setup
    blocked = []
    engine = build()
    engine._on_blocked = lambda: blocked.append(1)
    handler.fail = {f"a{i}": Exception("HTTP Error 429: Too Many Requests") for i in range(6)}
    first, second = engine.add("a/6", "music"), engine.add("b/2", "music")
    wait_for(lambda: first.resolved and second.resolved and not engine._active)
    assert first.state is second.state is JobState.PAUSED
    assert not any(task.error for task in first.tasks) and len(blocked) == 1
    assert "YouTube" in presenter.snapshot(engine.jobs, 0, 1, set())["jobs"][0]["notice"]
    assert len(handler.started) <= 3  # it did not try all of them

    handler.fail.clear()
    handler.gate.set()
    engine.resume_all()
    wait_for(lambda: first.state is second.state is JobState.DONE)
    assert not first.notice


def test_a_block_while_reading_a_link_keeps_the_link(setup, monkeypatch):
    build, handler, *_ = setup
    handler.gate.set()
    answers = [DownloadFailure("limited", engine_module.BLOCKED), None]

    class Blocked(FakeSource):
        def resolve(self, url):
            if failure := answers.pop(0):
                raise failure
            return super().resolve(url)

    source = Blocked()
    monkeypatch.setattr(engine_module, "find_source", lambda url: source)
    engine = build()
    job = engine.add("a/1", "music")
    wait_for(lambda: job.state is JobState.PAUSED)
    engine.resume(job.id)
    wait_for(lambda: job.state is JobState.DONE)


def test_pacer_allows_a_burst_then_spreads():
    pacer, control = Pacer(burst=3, gap=0.1), Control()
    begin = time.monotonic()
    times = []
    for _ in range(5):
        pacer.wait(control)
        times.append(time.monotonic() - begin)
    assert times[2] < 0.05 and 0.07 < times[3] < 0.2 and 0.17 < times[4] < 0.3
    control.pause()
    with pytest.raises(Paused):
        pacer.wait(control)
    assert pacer.count() - time.monotonic() < 0.15  # the cancelled one does not count
