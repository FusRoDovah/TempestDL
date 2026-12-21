"""User settings: defaults, validation and persistence."""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, Callable

from tempestdl.core import paths

CHOICES: dict[str, tuple[str, ...]] = {
    "audio_quality": ("FLAC 24-bit", "MP3 320kbps", "AAC 256kbps"),
    "video_quality": ("2160p 4K", "1080p60 MP4", "720p MP4"),
    "video_codec": ("H.265 (HEVC)", "AV1", "H.264"),
    "compression": ("Lossless", "Balanced (CRF 20)", "Compact (CRF 26)"),
    "stream_mode": ("Video + Audio", "Video Only", "Audio Only"),
    "rate_unit": ("MB/s", "Mbps", "KB/s", "Kbps"),
    "notif_sound": ("Rimuru Chime", "Great Sage Ping", "Magicule Pulse", "Silent"),
    "look": ("Classic", "Tempest theme"),
}
RANGES = {"rate_value": (1, 100), "max_parallel": (1, 8)}
UNIT_BYTES = {"MB/s": 1_000_000, "Mbps": 125_000, "KB/s": 1_000, "Kbps": 125}


@dataclass
class Settings:
    music_dir: str = "~/Music/TempestDL"
    music_overwrite: bool = False
    video_dir: str = "~/Videos/TempestDL"
    video_overwrite: bool = False
    playlist_folder: bool = True
    folder_cover: bool = True
    fix_metadata: bool = True
    audio_quality: str = "FLAC 24-bit"
    video_quality: str = "1080p60 MP4"
    advanced: bool = False
    video_codec: str = "H.265 (HEVC)"
    compression: str = "Balanced (CRF 20)"
    normalize: bool = True
    stream_mode: str = "Video + Audio"
    split_audio: bool = True
    rate_value: int = 15
    rate_unit: str = "MB/s"
    max_parallel: int = 4
    notifications: bool = True
    home_share: bool = True  # recent downloads for TempestHome (system/shared.py)
    notif_sound: str = "Rimuru Chime"
    look: str = "Classic"
    theme_art: bool = True  # the Tempest theme's animated background art, when it has one

    @property
    def rate_bytes(self) -> float:
        return self.rate_value * UNIT_BYTES[self.rate_unit]


DEFAULTS = Settings()


def validate(key: str, value: Any) -> Any:
    """Return the cleaned value or raise ValueError."""
    if key not in {f.name for f in fields(Settings)}:
        raise ValueError(f"Unknown setting: {key}")
    default = getattr(DEFAULTS, key)
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be on or off")
        return value
    if key in RANGES:
        low, high = RANGES[key]
        return max(low, min(high, int(value)))
    if key in CHOICES:
        if value not in CHOICES[key]:
            raise ValueError(f"Unsupported value for {key}: {value}")
        return value
    value = str(value).strip()  # what is left are the two folders
    if not paths.expand(value).is_absolute():
        raise ValueError("Please enter a full folder path")
    return value


class SettingsStore:
    """Thread-safe settings holder that saves every change."""

    def __init__(self, file: Path) -> None:
        self._file = file
        self._lock = threading.Lock()
        self._listeners: list[Callable[[Settings], None]] = []
        self._current = Settings()
        stored = paths.read_json(file)
        for key, value in (stored.items() if isinstance(stored, dict) else ()):
            try:
                setattr(self._current, key, validate(key, value))
            except (ValueError, TypeError):
                continue  # an outdated or damaged entry falls back to its default

    def get(self) -> Settings:
        with self._lock:
            return Settings(**asdict(self._current))

    def set(self, key: str, value: Any) -> Settings:
        value = validate(key, value)
        with self._lock:
            setattr(self._current, key, value)
            snapshot = Settings(**asdict(self._current))
            paths.write_json(self._file, asdict(snapshot))
        for listener in self._listeners:
            listener(snapshot)
        return snapshot

    def subscribe(self, listener: Callable[[Settings], None]) -> None:
        self._listeners.append(listener)
