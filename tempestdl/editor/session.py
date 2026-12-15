"""The file that is open in the cut panel: details, preview and waveform."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
import uuid
from array import array
from pathlib import Path
from typing import Any

from tempestdl.core.control import Control
from tempestdl.core.cuts import AUDIO_SUFFIXES, VIDEO_SUFFIXES
from tempestdl.core.errors import DownloadFailure
from tempestdl.editor.media_server import MediaServer
from tempestdl.pipeline import ffmpeg
from tempestdl.pipeline.cutter import COPIED, RECODED
from tempestdl.system import tools

_RATE = 8000            # samples per second read for the waveform
_PEAKS_PER_SECOND = 20
_MAX_PEAKS = 36_000


class Session:
    def __init__(self, file: Path, server: MediaServer, temp: Path) -> None:
        if not file.is_file():
            raise DownloadFailure("This file does not exist any more")
        if file.suffix.lower() not in AUDIO_SUFFIXES + VIDEO_SUFFIXES:
            raise DownloadFailure("This type of file cannot be cut")
        details = ffmpeg.probe(file)
        if not details["duration"] or not details["streams"]:
            raise DownloadFailure("This file contains neither sound nor video")
        self.file = file
        self.duration: float = details["duration"]
        self.has_video = "video" in details["streams"]
        self.has_audio = "audio" in details["streams"]
        self.preview_progress = 0.0
        self._codec = details["streams"].get("audio")
        self._server = server
        self._folder = temp / f"preview-{uuid.uuid4().hex[:8]}"
        self._control = Control()
        self._lock = threading.Lock()
        self._url = server.share(file)

    def describe(self) -> dict[str, Any]:
        method = "video" if self.has_video else "copy" if self._codec in COPIED else \
            "lossy" if self._codec in RECODED else "lossless"
        return {"name": self.file.name, "duration": self.duration, "video": self.has_video,
                "audio": self.has_audio, "method": method, "url": self._url}

    def waveform(self) -> list[int]:
        """Loudest level (0-100) of many equally long pieces of the file."""
        program = tools.find("ffmpeg")
        if not self.has_audio or not program:
            return []
        count = max(1, min(_MAX_PEAKS, int(self.duration * _PEAKS_PER_SECOND)))
        size = 2 * max(1, round(self.duration * _RATE / count))  # bytes of one piece
        peaks: list[int] = []
        process = subprocess.Popen(
            [program, "-v", "error", "-nostdin", "-i", str(self.file), "-map", "0:a:0", "-ac", "1",
             "-ar", str(_RATE), "-f", "s16le", "pipe:1"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=ffmpeg.NO_WINDOW)
        try:
            assert process.stdout
            while block := process.stdout.read(size * 500):
                self._control.check()
                samples = array("h", block[:len(block) // 2 * 2])
                for start in range(0, len(samples), size // 2):
                    piece = samples[start:start + size // 2]
                    peaks.append(min(100, max(max(piece), -min(piece)) * 100 // 32767))
        finally:
            process.kill()
            process.wait()
            process.stdout.close()
        return peaks

    def make_preview(self) -> str:
        """A small copy for files the window cannot play itself, e.g. H.265."""
        with self._lock:
            self._control.check()
            self._folder.mkdir(parents=True, exist_ok=True)
            copy = self._folder / "preview.mp4"
            video = ["-map", "0:v:0", "-vf", "scale=-2:'min(480,ih)'", "-c:v", "libx264",
                     "-preset", "ultrafast", "-crf", "28", "-pix_fmt", "yuv420p", "-g", "30"]

            def on_progress(done: float) -> None:
                self.preview_progress = done

            ffmpeg.run(["-i", str(self.file), *(video if self.has_video else ["-vn"]),
                        "-map", "0:a:0?", "-c:a", "aac", "-b:a", "160k", "-ac", "2",
                        "-movflags", "+faststart", str(copy)],
                       self._control, self.duration, on_progress)
            self._url = self._server.share(copy)
            return self._url

    def close(self) -> None:
        self._control.cancel()
        self._server.clear()
        with self._lock:  # wait until ffmpeg has stopped
            for _ in range(10):
                shutil.rmtree(self._folder, ignore_errors=True)
                if not self._folder.exists():
                    break
                time.sleep(0.2)  # the player may still be reading the copy
