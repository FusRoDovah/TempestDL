"""Data that flows between sources, engine, pipeline and UI."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from dataclasses import asdict, dataclass, field, fields
from enum import StrEnum
from typing import Any

from tempestdl.core.control import Control, SpeedMeter


class TaskKind(StrEnum):
    SPOTIFY_TRACK = "spotify_track"
    YT_AUDIO = "yt_audio"
    YT_VIDEO = "yt_video"
    CUT = "cut"  # `track.url` is the path of a local file


class TaskState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    FAILED = "failed"
    DONE = "done"


class JobState(StrEnum):
    RESOLVING = "resolving"
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    FAILED = "failed"
    DONE = "done"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _load(cls: type, data: dict[str, Any], **extra: Any) -> Any:
    names = {f.name for f in fields(cls) if f.init}
    return cls(**{k: v for k, v in data.items() if k in names} | extra)


@dataclass
class Track:
    """What is known about a piece of media before and after matching."""

    title: str
    url: str
    artists: list[str] = field(default_factory=list)
    album: str | None = None
    album_artist: str | None = None
    duration: float | None = None
    track_no: int | None = None
    track_total: int | None = None
    disc_no: int | None = None
    date: str | None = None
    cover_url: str | None = None
    isrc: str | None = None
    explicit: bool | None = None
    artist_ids: list[str] = field(default_factory=list)  # at the source, e.g. Spotify

    @property
    def artist(self) -> str:
        return ", ".join(self.artists)

    @property
    def label(self) -> str:
        return f"{self.artist} - {self.title}" if self.artists else self.title


@dataclass
class Collection:
    """Result of resolving a URL: one item or a whole playlist."""

    title: str
    tracks: list[Track]
    is_playlist: bool
    provider: str
    cover_url: str | None = None


@dataclass
class JobOptions:
    """Settings frozen at the moment the URL was queued."""

    audio_quality: str
    video_quality: str
    advanced: bool
    video_codec: str
    compression: str
    normalize: bool
    stream_mode: str
    split_audio: bool
    fix_metadata: bool
    playlist_folder: bool
    music_dir: str
    music_overwrite: bool
    video_dir: str
    video_overwrite: bool
    folder_cover: bool = True


@dataclass(eq=False)
class Task:
    """One file to produce. Occupies one download slot while transferring."""

    kind: TaskKind
    track: Track
    target: str  # final file
    overwrite: bool
    id: str = field(default_factory=new_id)
    state: TaskState = TaskState.QUEUED
    stage: str = ""
    progress: float = 0.0
    downloaded: int = 0
    total: int = 0
    error: str = ""
    error_kind: str = ""
    note: str = ""
    match_url: str = ""
    match_label: str = ""
    keep: list[list[float]] = field(default_factory=list)  # cuts only: [start, end] in seconds
    # Runtime only
    control: Control = field(default_factory=Control, repr=False)
    meter: SpeedMeter = field(default_factory=SpeedMeter, repr=False)
    in_slot: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = {f.name: getattr(self, f.name) for f in fields(self)
                if f.name not in ("control", "meter", "in_slot", "track")}
        data["track"] = asdict(self.track)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Task:
        task = _load(cls, data, track=_load(Track, data["track"]))
        task.kind, task.state = TaskKind(task.kind), TaskState(task.state)
        if task.state is TaskState.RUNNING:
            task.state, task.stage = TaskState.QUEUED, ""
        return task


@dataclass(eq=False)
class Job:
    """One queue entry, created from one URL."""

    url: str
    mode: str  # "music", "youtube" or "cut"
    options: JobOptions
    id: str = field(default_factory=new_id)
    title: str = ""
    provider: str = ""
    is_playlist: bool = False
    folder: str = ""
    cover_url: str | None = None
    tasks: list[Task] = field(default_factory=list)
    resolved: bool = False
    paused: bool = False
    error: str = ""
    error_kind: str = ""
    batch: int = 0
    announced: bool = False
    notice: str = ""  # why the app paused this job by itself
    added_at: str = field(default_factory=now_iso)
    settled_at: str = ""

    @property
    def state(self) -> JobState:
        if not self.resolved:
            if self.error:
                return JobState.FAILED
            return JobState.PAUSED if self.paused else JobState.RESOLVING
        states = {task.state for task in self.tasks}
        if states & {TaskState.QUEUED, TaskState.RUNNING}:
            if self.paused:
                return JobState.PAUSED
            if states == {TaskState.QUEUED}:
                return JobState.QUEUED
            return JobState.RUNNING
        return JobState.FAILED if TaskState.FAILED in states else JobState.DONE

    @property
    def settled(self) -> bool:
        return self.state in (JobState.FAILED, JobState.DONE)

    def to_dict(self) -> dict[str, Any]:
        data = {f.name: getattr(self, f.name) for f in fields(self)
                if f.name not in ("options", "tasks")}
        return data | {"options": asdict(self.options),
                       "tasks": [task.to_dict() for task in self.tasks]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Job:
        return _load(cls, data, options=_load(JobOptions, data["options"]),
                     tasks=[Task.from_dict(t) for t in data["tasks"]])
