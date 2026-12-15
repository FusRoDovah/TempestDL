"""Corrects audio metadata with the Beets autotagger.

Beets runs inside this process with its own configuration folder
(%APPDATA%/TempestDL/beets/config.yaml), so a Beets setup the user already
has is neither read nor changed. Files stay where they are; only tags change.
"""

from __future__ import annotations

import logging
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from tempestdl.core import paths
from tempestdl.core.control import Control

log = logging.getLogger(__name__)

DEFAULT_CONFIG = """\
# Beets configuration used by TempestDL. Any autotagger option works here, see
# https://beets.readthedocs.io/en/stable/reference/config.html
plugins: musicbrainz
musicbrainz:
  search_limit: 3
import:
  write: yes
  from_scratch: no
"""

MAX_DISTANCE = 0.15   # 0 is a perfect match, 1 is none at all
MAX_LENGTH_GAP = 8.0  # seconds; a larger gap means another version of the song
ATTEMPTS = 3

# Additions that MusicBrainz does not keep in titles. "Live", "Remix" or
# "Acoustic" are not listed on purpose: they are different recordings.
_NOISE = re.compile(
    r"\s*[(\[](?:feat\.?|ft\.?|with|official|lyrics?|audio|visuali[sz]er|hd|hq|4k)\b[^)\]]*[)\]]"
    r"|\s+-\s+(?:\d{4}\s+)?(?:digital(?:ly)?\s+)?remaster(?:ed)?\b.*$"
    r"|\s*[(\[](?:\d{4}\s+)?(?:digital(?:ly)?\s+)?remaster(?:ed)?\b[^)\]]*[)\]]",
    re.IGNORECASE,
)


_VERSION = re.compile(r"[(\[]([^)\]]+)[)\]]|\s-\s(.+)$")


def clean_title(title: str) -> str:
    return _NOISE.sub("", title).strip() or title


def adds_version(original: str, candidate: str) -> bool:
    """Whether `candidate` names a version, like "(radio edit)", that `original` lacks."""
    known = original.casefold()
    return any((bracket or suffix).strip().casefold() not in known
               for bracket, suffix in _VERSION.findall(clean_title(candidate)))


@dataclass
class FixResult:
    applied: bool
    message: str


class _ErrorCounter(logging.Handler):
    """Beets logs failed searches and then reports "no match". Tell them apart."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.hits = 0

    def emit(self, record: logging.LogRecord) -> None:
        if "error" in record.getMessage().lower():
            self.hits += 1


class BeetsFixer:
    def __init__(self) -> None:
        # Beets keeps global state, and MusicBrainz allows one request per second.
        self._lock = threading.Lock()
        self._errors = _ErrorCounter()
        self._ready = False

    def fix(self, file: Path, control: Control) -> FixResult:
        while not self._lock.acquire(timeout=0.25):
            control.check()
        try:
            self._load()
            return self._fix(file, control)
        finally:
            self._lock.release()

    def _load(self) -> None:
        if self._ready:
            return
        folder = paths.config_dir() / "beets"
        folder.mkdir(parents=True, exist_ok=True)
        config_file = folder / "config.yaml"
        if not config_file.exists():
            config_file.write_text(DEFAULT_CONFIG, encoding="utf-8")
        os.environ["BEETSDIR"] = str(folder)
        from beets import plugins
        plugins.load_plugins()
        logging.getLogger("beets").addHandler(self._errors)
        self._ready = True

    def _fix(self, file: Path, control: Control) -> FixResult:
        from beets.autotag import Source, tag_item
        from beets.library import Item

        item = Item.from_path(os.fsencode(file))
        original_title = item.title
        item.title = clean_title(original_title)

        for attempt in range(ATTEMPTS):
            control.check()
            self._errors.hits = 0
            candidates = tag_item(Source.from_item(item)).candidates
            if candidates or not self._errors.hits:
                break
            control.sleep(2.0 * (attempt + 1))
        else:
            return FixResult(False, "MusicBrainz unreachable, kept source tags")

        for match in candidates:
            distance = float(match.distance)
            if distance > MAX_DISTANCE:
                break  # sorted, so the rest is worse
            if match.info.length and item.length \
                    and abs(match.info.length - item.length) > MAX_LENGTH_GAP:
                continue
            if adds_version(original_title, match.info.title or ""):
                continue
            match.apply_metadata()
            item.write()
            return FixResult(True, f"Beets {round((1 - distance) * 100)}%")
        log.info("No confident match for %s", original_title)
        return FixResult(False, "No Beets match, kept source tags")
