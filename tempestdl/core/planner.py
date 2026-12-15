"""Decides which files a resolved URL turns into, and where they go."""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path

from tempestdl.core.models import Collection, Job, JobOptions, Task, TaskKind, Track
from tempestdl.core.paths import expand, safe_name
from tempestdl.core.settings import Settings

AUDIO_SUFFIX = {"FLAC 24-bit": ".flac", "MP3 320kbps": ".mp3", "AAC 256kbps": ".m4a"}


def freeze(settings: Settings) -> JobOptions:
    return JobOptions(**{f.name: getattr(settings, f.name) for f in fields(JobOptions)})


def plan(job: Job, found: Collection) -> None:
    """Fill `job` with its title, folder and tasks."""
    options = job.options
    job.title, job.provider, job.is_playlist = found.title, found.provider, found.is_playlist
    job.cover_url = found.cover_url
    subfolder = safe_name(found.title) if found.is_playlist and options.playlist_folder else ""
    suffix = AUDIO_SUFFIX[options.audio_quality]
    used: set[str] = set()

    def add(kind: TaskKind, track: Track, folder: Path, name: str, ext: str,
            overwrite: bool) -> None:
        target = folder / f"{name}{ext}"
        number = 2
        while str(target).lower() in used:  # different tracks may share a title
            target = folder / f"{name} ({number}){ext}"
            number += 1
        used.add(str(target).lower())
        job.tasks.append(Task(kind, track, str(target), overwrite))

    if job.mode == "music":
        folder = expand(options.music_dir) / subfolder
        job.folder = str(folder)
        for track in found.tracks:
            spotify = found.provider == "spotify"
            add(TaskKind.SPOTIFY_TRACK if spotify else TaskKind.YT_AUDIO, track, folder,
                safe_name(track.label if spotify else track.title), suffix,
                options.music_overwrite)
        return

    base = expand(options.video_dir)
    audio_only = options.stream_mode == "Audio Only"
    audio_folder = (base / "Audio" if options.split_audio else base) / subfolder
    job.folder = str(audio_folder if audio_only else base / subfolder)
    for track in found.tracks:
        name = safe_name(track.title)
        if not audio_only:
            add(TaskKind.YT_VIDEO, track, base / subfolder, name, ".mp4", options.video_overwrite)
        if audio_only or options.split_audio:
            add(TaskKind.YT_AUDIO, track, audio_folder, name, suffix, options.video_overwrite)
