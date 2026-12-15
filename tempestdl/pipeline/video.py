"""Produces MP4 files from YouTube videos."""

from __future__ import annotations

from pathlib import Path

from tempestdl.core import paths
from tempestdl.pipeline import ffmpeg, ytdlp
from tempestdl.pipeline.base import Context, Transferred

_HEIGHTS = {"2160p 4K": 2160, "1080p60 MP4": 1080, "720p MP4": 720}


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
            postprocessors=[{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"},
                            {"key": "FFmpegMetadata"}],
        )
        return Transferred(file, info)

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
                        *audio, "-movflags", "+faststart", str(file)],
                       task.control, details["duration"], on_progress)
        task.control.check()
        paths.publish_file(file, Path(task.target))
