"""Registry of supported sources."""

from __future__ import annotations

from tempestdl.core.errors import DownloadFailure
from tempestdl.sources.base import Source
from tempestdl.sources.spotify import SpotifySource
from tempestdl.sources.youtube import YouTubeSource

SOURCES: list[Source] = [SpotifySource(), YouTubeSource()]


def find_source(url: str) -> Source:
    for source in SOURCES:
        if source.matches(url):
            return source
    raise DownloadFailure("This link is not supported. Paste a Spotify or YouTube URL.")


def get_source(name: str) -> Source:
    return next(source for source in SOURCES if source.name == name)
