"""Downloads the subtitles the creator of a YouTube video has provided.

Automatic captions and their translations are not included.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any, BinaryIO

from yt_dlp.utils import DownloadCancelled, ISO639Utils

from tempestdl.core.control import Control
from tempestdl.core.errors import BLOCKED, describe
from tempestdl.pipeline import ytdlp
from tempestdl.pipeline.base import Subtitle

log = logging.getLogger(__name__)
_PAUSE = 0.3  # seconds between two subtitles; some videos have fifty


def choose(info: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """(language, file) of each provided subtitle.

    The spoken language comes first, then English: some players show the first one.
    """
    spoken = (info.get("language") or "").split("-")[0]

    def order(item: tuple[str, Any]) -> tuple[bool, bool]:
        base = item[0].split("-")[0]
        return base != spoken, base != "en"

    found = []
    for language, files in sorted((info.get("subtitles") or {}).items(), key=order):
        file = next((f for f in files if f.get("ext") == "vtt" and f.get("url")), None)
        if file and language != "live_chat":
            found.append((language, file))
    return found


def fetch(info: dict[str, Any], folder: Path, control: Control) -> list[Subtitle]:
    """Whatever can be downloaded. A missing subtitle is no reason to lose the video."""
    result = []
    for index, (language, file) in enumerate(choose(info)):
        if index:
            control.sleep(_PAUSE)
        target = folder / f"subtitle-{index}.vtt"
        try:
            ytdlp.download_file(file, target, info.get("http_headers"))
            if "-->" not in target.read_text(encoding="utf-8", errors="replace"):
                continue  # empty
        except DownloadCancelled:
            raise
        except Exception as exc:
            log.warning("Subtitle %s of %s failed: %s", language, info.get("id"), exc)
            if describe(exc).kind == BLOCKED:
                break  # asking for more would only prolong it
            continue
        result.append(Subtitle(target, iso_code(language), file.get("name") or language))
    return result


def iso_code(language: str) -> str:
    base = language.split("-")[0].lower()
    return base if len(base) == 3 else ISO639Utils.short2long(base) or "und"


def hide(video: Path) -> None:
    """Switch all subtitles of an MP4 file off until someone selects them.

    FFmpeg always switches the first one on and has no option for this. Only the "enabled" bit in
    the header (tkhd) of these tracks is changed.
    """
    with video.open("r+b") as file:
        size = video.stat().st_size
        for moov in _boxes(file, 0, size, b"moov"):
            for track in _boxes(file, *moov, b"trak"):
                for media in _boxes(file, *track, b"mdia"):
                    for start, _ in _boxes(file, *media, b"hdlr"):
                        file.seek(start + 8)
                        if file.read(4) != b"sbtl":
                            continue
                        for header, _ in _boxes(file, *track, b"tkhd"):
                            file.seek(header + 3)  # last of the three flag bytes
                            flags = file.read(1)[0]
                            file.seek(header + 3)
                            file.write(bytes([flags & ~1]))


def _boxes(file: BinaryIO, start: int, end: int, kind: bytes) -> Iterator[tuple[int, int]]:
    """Start and end of the content of each MP4 box of one kind."""
    while start + 8 <= end:
        file.seek(start)
        head = file.read(16)
        size, content = int.from_bytes(head[:4], "big"), start + 8
        if size == 1:  # the real size follows
            size, content = int.from_bytes(head[8:], "big"), start + 16
        elif size == 0:  # up to the end
            size = end - start
        if size < content - start:
            raise ValueError("Damaged MP4 file")
        if head[4:8] == kind:
            yield content, start + size
        start += size
