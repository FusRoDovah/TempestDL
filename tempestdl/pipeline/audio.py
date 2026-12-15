"""Produces tagged audio files from Spotify tracks and YouTube videos."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from yt_dlp.utils import DownloadCancelled

from tempestdl.core import paths
from tempestdl.core.models import TaskKind, Track
from tempestdl.pipeline import ffmpeg, matcher, tagging, ytdlp
from tempestdl.pipeline.base import Context, Transferred
from tempestdl.sources import get_source

log = logging.getLogger(__name__)
_TRANSFER_SHARE = 0.85


class AudioHandler:
    def transfer(self, ctx: Context) -> Transferred:
        task = ctx.task
        if task.kind is TaskKind.SPOTIFY_TRACK and not task.match_url:
            task.stage = "Reading metadata"
            try:
                task.track = get_source(ctx.provider).complete(task.track)
            except Exception as exc:  # album and cover are nice to have
                log.warning("No full metadata for %s: %s", task.track.label, exc)
            task.control.check()
            task.stage = "Matching"
            match = matcher.find_match(task.track)
            task.match_url, task.match_label = match.url, match.label
            task.control.check()
        task.stage = "Downloading"
        file, info = ytdlp.download(task.match_url or task.track.url, task, ctx.workdir,
                                    ctx.limiter, _TRANSFER_SHARE, format="ba/b")
        if task.kind is TaskKind.YT_AUDIO:
            task.track = refine(task.track, info)
        return Transferred(file, info)

    def finish(self, ctx: Context, media: Transferred) -> None:
        task, options = ctx.task, ctx.options
        task.stage = "Converting"
        suffix, codec = ffmpeg.AUDIO_FORMATS[options.audio_quality]
        output = ctx.workdir / f"final{suffix}"
        filters = []
        if options.advanced and options.normalize:
            filters = ["-af", ffmpeg.loudness_filter(media.file, task.control)]

        def on_progress(done: float) -> None:
            task.progress = _TRANSFER_SHARE + 0.1 * done

        ffmpeg.run(["-i", str(media.file), "-map", "0:a:0", "-vn", "-map_metadata", "-1",
                    *filters, *codec, str(output)],
                   task.control, ffmpeg.probe(media.file)["duration"], on_progress)

        task.stage = "Tagging"
        tagging.write_tags(output, task.track)
        if options.fix_metadata:
            task.stage = "Fixing metadata"
            task.note = self._fix(ctx, output)
        task.control.check()
        paths.publish_file(output, Path(task.target))

    @staticmethod
    def _fix(ctx: Context, file: Path) -> str:
        try:
            return ctx.beets.fix(file, ctx.task.control).message
        except DownloadCancelled:
            raise
        except Exception:  # never lose a good download over its tags
            log.exception("Beets failed for %s", ctx.task.track.label)
            return "Beets failed, kept source tags"


def refine(track: Track, info: dict[str, Any]) -> Track:
    """Replace video title and channel by music metadata where YouTube has it."""
    title, artists = info.get("track"), info.get("artists") or []
    if not title:
        head, dash, tail = track.title.partition(" - ")
        if dash and head.strip() and tail.strip():
            title, artists = tail.strip(), [head.strip()]
    released = str(info.get("release_year") or "") or None
    return Track(
        title=title or track.title, url=track.url, artists=artists or track.artists,
        album=info.get("album") or track.album, duration=info.get("duration") or track.duration,
        date=released or track.date, cover_url=track.cover_url,
    )
