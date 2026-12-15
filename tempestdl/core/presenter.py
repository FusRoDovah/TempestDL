"""Turns the queue into the plain data the user interface draws."""

from __future__ import annotations

from typing import Any, Iterable

from tempestdl.core.models import Job, JobState, Task, TaskKind, TaskState
from tempestdl.core.paths import shorten

_AUDIO_BYTES_PER_SECOND = 16_000  # typical YouTube audio, used until the size is known


def _size(task: Task) -> int:
    if task.state is TaskState.DONE or task.total:
        return task.total
    if task.kind not in (TaskKind.YT_VIDEO, TaskKind.CUT) and task.track.duration:
        return int(task.track.duration * _AUDIO_BYTES_PER_SECOND)
    return 0


def _eta(tasks: Iterable[Task], speed: float) -> int | None:
    open_tasks = [t for t in tasks if t.state in (TaskState.QUEUED, TaskState.RUNNING)]
    if speed < 1 or any(not _size(task) for task in open_tasks):
        return None
    return int(sum(max(0, _size(task) - task.downloaded) for task in open_tasks) / speed)


def _average(tasks: list[Task]) -> float:
    counted = [t for t in tasks if t.state is not TaskState.FAILED] or tasks
    return sum(task.progress for task in counted) / len(counted) if counted else 0.0


def _quality(job: Job) -> str:
    options = job.options
    if job.mode == "cut":
        return "Cut" if len(job.tasks) == 1 else f"Cut into {len(job.tasks)} files"
    audio = options.audio_quality
    if job.mode == "music" or options.stream_mode == "Audio Only":
        return audio
    video = options.video_quality + (" (no sound)" if options.stream_mode == "Video Only" else "")
    return f"{video} + Split /Audio" if options.split_audio else video


def _stream(task: Task, speed: float) -> dict[str, Any]:
    return {
        "id": task.id, "name": task.target.replace("\\", "/").rsplit("/", 1)[-1],
        "video": task.kind is TaskKind.YT_VIDEO, "state": task.state, "stage": task.stage,
        "progress": task.progress, "speed": speed, "note": task.note, "error": task.error,
        "match": task.match_label,
    }


def _job(job: Job, expanded: bool) -> dict[str, Any]:
    speeds = {task.id: task.meter.rate() for task in job.tasks if task.state is TaskState.RUNNING}
    speed = sum(speeds.values())
    failed = [task for task in job.tasks if task.state is TaskState.FAILED]
    running = [task for task in job.tasks if task.state is TaskState.RUNNING]
    return {
        "id": job.id, "state": job.state, "mode": job.mode,
        "title": job.title or job.url, "playlist": job.is_playlist,
        "quality": _quality(job), "folder": shorten(job.folder) if job.folder else "",
        "progress": _average(job.tasks), "speed": speed, "eta": _eta(job.tasks, speed),
        "downloaded": sum(task.downloaded for task in job.tasks),
        "size": sum(_size(task) for task in job.tasks),
        "count": len(job.tasks),
        "done": sum(task.state is TaskState.DONE for task in job.tasks),
        "failed": len(failed),
        "stage": running[0].stage if len(running) == 1 else "",
        "notice": job.notice if job.paused else "",
        "error": job.error or (failed[0].error if failed else ""),
        "network": "network" in (job.error_kind, *(task.error_kind for task in failed)),
        "file": job.tasks[0].id if len(job.tasks) == 1 and job.state is JobState.DONE else "",
        "streams": [_stream(t, speeds.get(t.id, 0.0)) for t in job.tasks] if expanded else None,
    }


def _engine_state(jobs: list[Job]) -> str:
    states = {job.state for job in jobs}
    if states & {JobState.RESOLVING, JobState.QUEUED, JobState.RUNNING}:
        return "downloading"
    if JobState.PAUSED in states:
        return "paused"
    return "complete" if JobState.DONE in states else "idle"


def snapshot(jobs: list[Job], active: int, batch: int, expanded: set[str]) -> dict[str, Any]:
    tasks = [task for job in jobs if job.batch == batch for task in job.tasks]
    cards = [_job(job, job.id in expanded) for job in jobs]
    speed = sum(card["speed"] for card in cards)
    running = [task for job in jobs if not job.paused for task in job.tasks
               if task.state is TaskState.RUNNING]
    return {
        "state": _engine_state(jobs), "jobs": cards, "active": active,
        "total": {
            "progress": _average(tasks), "speed": speed, "eta": _eta(tasks, speed),
            "downloaded": sum(task.downloaded for task in tasks),
            "size": sum(_size(task) for task in tasks),
        },
        "streams": [{"title": task.track.title, "video": task.kind is TaskKind.YT_VIDEO,
                     "stage": task.stage, "progress": task.progress, "speed": task.meter.rate()}
                    for task in running[:2]],
    }
