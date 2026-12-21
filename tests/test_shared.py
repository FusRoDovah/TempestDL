"""What TempestDL shares with TempestHome."""

import json

from tempestdl.core import planner
from tempestdl.core.models import Collection, Job, TaskState, Track
from tempestdl.core.settings import Settings
from tempestdl.system.shared import Shared, item


def album(*titles):
    job = Job("url", "music", planner.freeze(Settings(music_dir="C:/M", video_dir="C:/V")), title="My Album")
    planner.plan(job, Collection("My Album", [Track(t, "u", ["A"]) for t in titles], True, "spotify"))
    job.resolved = True
    return job


def test_items_follow_the_jobs(tmp_path):
    job = album("One", "Two", "Three")
    job.tasks[0].state, job.tasks[0].progress = TaskState.DONE, 1.0
    job.tasks[1].state, job.tasks[1].progress = TaskState.RUNNING, 0.5
    running = item(job)
    assert running["subtitle"] == "Downloading · 1 of 3"
    assert running["progress"] == 0.5
    assert running["path"].replace("\\", "/").startswith("C:/M")
    for task in job.tasks:
        task.state, task.progress = TaskState.DONE, 1.0
    job.settled_at = "2026-12-21T12:00:00Z"
    done = item(job)
    assert (done["subtitle"], done["progress"], done["at"]) == ("Done · 3 files", 1.0, "2026-12-21T12:00:00Z")

    shared = Shared(tmp_path)
    assert shared.write(shared.items([job]), True)
    data = json.loads(shared.file.read_text(encoding="utf-8"))
    assert (data["activityFile"], data["app"], data["items"][0]["title"]) == (1, "tempestdl", "My Album")
    assert not shared.write(shared.items([job]), True)  # unchanged
    assert shared.write([], False) and not shared.file.exists()


def test_old_queue_entries_get_a_time():
    data = album("One").to_dict()
    del data["added_at"], data["settled_at"]
    job = Job.from_dict(data)
    assert job.added_at and job.settled_at == ""
