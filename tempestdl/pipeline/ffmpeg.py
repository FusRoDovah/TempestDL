"""FFmpeg jobs with progress, pause/cancel and loudness normalisation."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from tempestdl.core.control import Control
from tempestdl.core.errors import DownloadFailure
from tempestdl.system import tools

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# FFmpeg 9 otherwise picks such a fine time unit for some files that the length of a chapter no
# longer fits into its field. It then drops the chapter.
MP4_TIME_UNIT = ["-movie_timescale", "1000"]
_LOUDNESS = "loudnorm=I=-14:TP=-1:LRA=11"

AUDIO_FORMATS: dict[str, tuple[str, list[str]]] = {
    "FLAC 24-bit": (".flac", ["-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24"]),
    "MP3 320kbps": (".mp3", ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3"]),
    "AAC 256kbps": (".m4a", ["-c:a", "aac", "-b:a", "256k"]),
}

_CRF = {"Balanced (CRF 20)": "20", "Compact (CRF 26)": "26"}


def video_codec_args(codec: str, compression: str) -> list[str]:
    crf = _CRF.get(compression)
    if codec == "H.264":
        return ["-c:v", "libx264", "-preset", "medium", *(["-crf", crf] if crf else ["-qp", "0"])]
    if codec == "AV1":
        quality = ["-crf", crf] if crf else ["-svtav1-params", "lossless=1"]
        return ["-c:v", "libsvtav1", "-preset", "8", *quality]
    quality = ["-crf", crf] if crf else ["-x265-params", "lossless=1"]
    return ["-c:v", "libx265", "-preset", "medium", *quality, "-tag:v", "hvc1"]


def run(args: list[str], control: Control, duration: float | None = None,
        on_progress: Callable[[float], None] | None = None) -> str:
    """Run ffmpeg and return its log. Pausing or cancelling kills the process."""
    program = tools.find("ffmpeg")
    if not program:
        raise DownloadFailure("FFmpeg was not found")
    command = [program, "-hide_banner", "-nostdin", "-y", "-nostats", "-progress", "pipe:1", *args]
    with tempfile.TemporaryFile() as log_file:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=log_file,
                                   text=True, creationflags=NO_WINDOW)
        try:
            assert process.stdout
            for line in process.stdout:
                control.check()
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and value.isdigit() and duration and on_progress:
                    on_progress(min(1.0, int(value) / 1e6 / duration))
            code = process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        log_file.seek(0)
        output = log_file.read().decode("utf-8", "replace")
    control.check()
    if code:
        reason = output.strip().splitlines()[-1] if output.strip() else f"exit code {code}"
        raise DownloadFailure(f"FFmpeg failed: {reason[:140]}")
    return output


def probe(file: Path) -> dict:
    """Duration, pixel format and the first stream of each type. A cover is not a video."""
    program = tools.find("ffprobe")
    if not program:
        raise DownloadFailure("FFprobe was not found")
    result = subprocess.run(
        [program, "-v", "error", "-show_entries", "format=duration:"
         "stream=codec_type,codec_name,pix_fmt:stream_disposition=attached_pic", "-of", "json", str(file)],
        capture_output=True, text=True, encoding="utf-8", creationflags=NO_WINDOW)
    if result.returncode:
        raise DownloadFailure("The file is damaged or not a media file")
    data = json.loads(result.stdout)
    streams = [s for s in data.get("streams", [])
               if not s.get("disposition", {}).get("attached_pic")]
    return {
        "duration": float(data.get("format", {}).get("duration") or 0) or None,
        "pixels": next((s["pix_fmt"] for s in streams if s.get("pix_fmt")), None),
        "streams": {s["codec_type"]: s.get("codec_name") for s in reversed(streams)
                    if s.get("codec_type") in ("audio", "video")},
    }


def loudness_filter(file: Path, control: Control) -> str:
    """Measure `file`, then return a filter that shifts it to -14 LUFS.

    The measuring pass allows a linear gain instead of live compression.
    """
    output = run(["-i", str(file), "-map", "0:a:0", "-af", f"{_LOUDNESS}:print_format=json",
                  "-f", "null", "-"], control)
    found = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", output)
    if not found:
        return _LOUDNESS
    data = json.loads(found.group())
    if "inf" in data["input_i"]:  # silence cannot be normalised
        return "anull"
    return (f"{_LOUDNESS}:linear=true:measured_I={data['input_i']}:measured_TP={data['input_tp']}"
            f":measured_LRA={data['input_lra']}:measured_thresh={data['input_thresh']}"
            f":offset={data['target_offset']},aresample=48000")
