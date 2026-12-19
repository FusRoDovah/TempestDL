"""Produces MP4 files from YouTube videos."""

from __future__ import annotations

import logging
from pathlib import Path

from tempestdl.core import paths
from tempestdl.core.errors import DownloadFailure
from tempestdl.pipeline import ffmpeg, subtitles, ytdlp
from tempestdl.pipeline.base import Context, Subtitle, Transferred

log = logging.getLogger(__name__)

_HEIGHTS = {"2160p 4K": 2160, "1080p60 MP4": 1080, "720p MP4": 720}

CHAPTER_OPTIONS = {
    "postprocessors": [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"},
                       {"key": "FFmpegMetadata", "add_chapters": True}],
    "postprocessor_args": {"metadata+ffmpeg_o": ffmpeg.MP4_TIME_UNIT},
}


class VideoHandler:
    def transfer(self, ctx: Context) -> Transferred:
        options, height = ctx.options, _HEIGHTS[ctx.options.video_quality]
        # H.264 plays everywhere but YouTube only has it up to 1080p.
        order = [f"res:{height}", "fps", *(["vcodec:h264"] if height <= 1080 else []), "acodec:aac"]
        ctx.task.stage = "Downloading"
        file, info = ytdlp.download(
            ctx.task.track.url, ctx.task, ctx.workdir, ctx.limiter,
            share=0.45 if options.advanced else 0.95,
            format="bv" if options.stream_mode == "Video Only" else "bv*+ba/b",
            format_sort=order,
            merge_output_format="mp4",
            **CHAPTER_OPTIONS,
        )
        ctx.task.stage = "Subtitles"
        return Transferred(file, info, subtitles.fetch(info, ctx.workdir, ctx.task.control))

    def finish(self, ctx: Context, media: Transferred) -> None:
        task, options, file = ctx.task, ctx.options, media.file
        if options.advanced:
            task.stage = "Compressing"
            details = ffmpeg.probe(file)
            audio = ["-an"]
            if "audio" in details["streams"]:
                audio = ["-map", "0:a:0", "-c:a", "copy"]
                if options.normalize:
                    audio = ["-map", "0:a:0", "-af", ffmpeg.loudness_filter(file, task.control),
                             "-c:a", "aac", "-b:a", "192k"]

            def on_progress(done: float) -> None:
                task.progress = 0.45 + 0.53 * done

            file = ctx.workdir / "final.mp4"
            ffmpeg.run(["-i", str(media.file), "-map", "0:v:0",
                        *ffmpeg.video_codec_args(options.video_codec, options.compression),
                        *audio, *ffmpeg.MP4_TIME_UNIT, "-movflags", "+faststart", str(file)],
                       task.control, details["duration"], on_progress)
        if media.subtitles:
            task.stage = "Adding subtitles"
            complete = ctx.workdir / "subtitled.mp4"
            try:
                ffmpeg.run(subtitle_args(file, media.subtitles, complete), task.control)
                subtitles.hide(complete)
                file = complete
            except (DownloadFailure, OSError, ValueError) as exc:  # never lose a good video over its subtitles
                log.warning("No subtitles for %s: %s", task.track.label, exc)
                media.subtitles = []
        task.note = describe(media)
        task.control.check()
        paths.publish_file(file, Path(task.target))


def subtitle_args(video: Path, found: list[Subtitle], output: Path) -> list[str]:
    """Copy `video` and add all subtitles as tracks that can be switched on."""
    inputs, maps = ["-i", str(video)], ["-map", "0:v:0", "-map", "0:a?"]
    for index, subtitle in enumerate(found):
        inputs += ["-i", str(subtitle.file)]
        maps += ["-map", f"{index + 1}:0", f"-metadata:s:s:{index}", f"language={subtitle.language}",
                 f"-metadata:s:s:{index}", f"title={subtitle.name}",
                 f"-metadata:s:s:{index}", f"handler_name={subtitle.name}"]
    return [*inputs, *maps, "-map_metadata", "0", "-map_chapters", "0", "-c", "copy",
            "-c:s", "mov_text", *ffmpeg.MP4_TIME_UNIT, "-movflags", "+faststart", str(output)]


def describe(media: Transferred) -> str:
    """Short text for the queue, e.g. "6 chapters, 2 subtitles"."""
    counts = (len(media.info.get("chapters") or []), "chapter"), (len(media.subtitles), "subtitle")
    return ", ".join(f"{count} {word}{'s' * (count > 1)}" for count, word in counts if count)
