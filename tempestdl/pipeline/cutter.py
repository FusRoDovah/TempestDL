"""Cuts parts out of a local file.

MP3 and AAC consist of packets of about 25 ms that can be joined without
encoding again, so nothing is lost. Other audio is cut at the exact sample.
Videos are encoded again, because without that they can only be cut at the
few full pictures they contain.
"""

from __future__ import annotations

from pathlib import Path

from mediafile import MediaFile

from tempestdl.core import paths
from tempestdl.core.errors import DownloadFailure
from tempestdl.core.models import Task
from tempestdl.pipeline import ffmpeg
from tempestdl.pipeline.base import Context, Transferred

COPIED = {"mp3", "aac"}
RECODED = {"opus": ["-c:a", "libopus", "-b:a", "192k"], "vorbis": ["-c:a", "libvorbis", "-q:a", "7"]}
_VIDEO_CODECS = {"hevc": "H.265 (HEVC)", "av1": "AV1"}
# They identify the uncut recording or describe its timing.
_STALE_TAGS = ("isrc", "mb_trackid", "mb_releasetrackid", "acoustid_id", "acoustid_fingerprint",
               "synced_lyrics")


class CutHandler:
    def transfer(self, ctx: Context) -> Transferred:
        source = Path(ctx.task.track.url)
        if not source.is_file():
            raise DownloadFailure("The original file does not exist any more")
        return Transferred(source, {})

    def finish(self, ctx: Context, media: Transferred) -> None:
        task, target = ctx.task, Path(ctx.task.target)
        task.stage, task.progress = "Cutting", 0.0
        details = ffmpeg.probe(media.file)
        streams = details["streams"]
        ctx.workdir.mkdir(parents=True, exist_ok=True)
        output = ctx.workdir / f"final{target.suffix}"

        def on_progress(done: float) -> None:
            task.progress = 0.98 * done

        if "video" in streams:
            args = video_args(media.file, task.keep, details)
        elif streams.get("audio") in COPIED:
            args = copy_args(media.file, task.keep, ctx.workdir / "parts.txt")
        elif "audio" in streams:
            args = audio_args(media.file, task.keep, streams["audio"])
        else:
            raise DownloadFailure("This file contains neither sound nor video")
        ffmpeg.run([*args, str(output)], task.control, task.track.duration, on_progress)
        if "video" not in streams:
            copy_tags(media.file, output, task)
        task.control.check()
        paths.publish_file(output, target)


def copy_args(source: Path, keep: list[list[float]], list_file: Path) -> list[str]:
    name = source.as_posix().replace("'", r"'\''")
    lines = [f"file '{name}'\ninpoint {start:.3f}\noutpoint {end:.3f}\n" for start, end in keep]
    list_file.write_text("ffconcat version 1.0\n" + "".join(lines), encoding="utf-8")
    return ["-f", "concat", "-safe", "0", "-i", str(list_file), "-map", "0:a:0", "-c", "copy",
            "-map_metadata", "-1"]


def _joined(keep: list[list[float]], video: bool, audio: bool) -> tuple[list[str], str]:
    """Input position and a filter that joins the parts as [v] and [a]."""
    offset = min(start for start, _ in keep)
    length = max(end for _, end in keep) - offset
    count, chains, pads = len(keep), [], [""] * len(keep)
    kinds = [("v", "", "PTS-STARTPTS")] * video + [("a", "a", "PTS-STARTPTS")] * audio
    for kind, prefix, reset in kinds:
        outputs = "".join(f"[{kind}s{index}]" for index in range(count))
        chains.append(f"[0:{kind}:0]{prefix}split={count}{outputs}")
        for index, (start, end) in enumerate(keep):
            chains.append(f"[{kind}s{index}]{prefix}trim={start - offset:.3f}:{end - offset:.3f},"
                          f"{prefix}setpts={reset}[{kind}{index}]")
            pads[index] += f"[{kind}{index}]"
    outputs = "[v]" * video + "[a]" * audio
    chains.append(f"{''.join(pads)}concat=n={count}:v={int(video)}:a={int(audio)}{outputs}")
    return ["-ss", f"{offset:.3f}", "-t", f"{length:.3f}"], ";".join(chains)


def audio_args(source: Path, keep: list[list[float]], codec: str) -> list[str]:
    position, graph = _joined(keep, video=False, audio=True)
    return [*position, "-i", str(source), "-filter_complex", graph, "-map", "[a]",
            "-map_metadata", "-1", *RECODED.get(codec, ["-c:a", codec])]


def video_args(source: Path, keep: list[list[float]], details: dict) -> list[str]:
    audio = "audio" in details["streams"]
    position, graph = _joined(keep, video=True, audio=audio)
    deep = "10" in (details.get("pixels") or "")  # HDR needs a codec with 10 bit
    codec = _VIDEO_CODECS.get(details["streams"]["video"], "H.265 (HEVC)" if deep else "H.264")
    sound = ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"] if audio else []
    return [*position, "-i", str(source), "-filter_complex", graph, "-map", "[v]",
            *ffmpeg.video_codec_args(codec, "Balanced (CRF 20)"), *sound,
            "-map_metadata", "0", "-map_chapters", "-1", "-movflags", "+faststart"]


def copy_tags(source: Path, output: Path, task: Task) -> None:
    """Give the new file the tags and cover of the original."""
    old, new = MediaFile(str(source)), MediaFile(str(output))
    # `art` is the first of `images`; the dates consist of year, month and day.
    tags = {key: value for key, value in old.as_dict().items()
            if value is not None and key not in (*_STALE_TAGS, "art", "date", "original_date")}
    if task.track.track_no:
        tags["title"] = f"{old.title or task.track.title} (Part {task.track.track_no})"
        tags["track"], tags["tracktotal"] = task.track.track_no, task.track.track_total
    new.update(tags)
    new.save()
