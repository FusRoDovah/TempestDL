"""Writes the metadata delivered by the source into an audio file."""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import requests
from mediafile import Image, ImageType, MediaFile

from tempestdl.core.models import Track

log = logging.getLogger(__name__)


def write_tags(file: Path, track: Track) -> None:
    media = MediaFile(str(file))
    media.title = track.title
    media.artist = track.artist or None
    media.artists = track.artists or None
    media.album = track.album
    media.albumartist = track.album_artist
    media.track = track.track_no
    media.tracktotal = track.track_total
    media.disc = track.disc_no
    media.isrc = track.isrc
    media.url = track.url
    if track.date:
        parts = [int(part) for part in track.date.split("-") if part.isdigit()]
        if len(parts) == 3:
            media.date = date(*parts)
        elif parts:
            media.year = parts[0]
    if cover := fetch_cover(track.cover_url):
        media.images = [Image(data=cover, desc="cover", type=ImageType.front)]
    media.save()


def fetch_cover(url: str | None) -> bytes | None:
    if not url:
        return None
    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        return response.content
    except requests.RequestException as exc:
        log.warning("Cover not available: %s", exc)  # a track without cover is still fine
        return None
