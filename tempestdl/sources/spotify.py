"""Spotify playlists, albums and tracks. Reads metadata only, without login."""

from __future__ import annotations

import re
import threading
from functools import lru_cache
from typing import TYPE_CHECKING, Any

from tempestdl.core.errors import NETWORK, DownloadFailure, describe
from tempestdl.core.models import Collection, Track

if TYPE_CHECKING:
    from spotdl.types.song import Song

_URL = re.compile(
    r"^(?:https?://open\.spotify\.com/(?:intl-[\w-]+/)?(?:user/[^/]+/)?|spotify:)"
    r"(track|album|playlist)[/:]([A-Za-z0-9]+)"
)


def _to_track(song: Song) -> Track:
    return Track(
        title=song.name, url=song.url, artists=list(song.artists or []),
        album=song.album_name or None, album_artist=song.album_artist or None,
        duration=song.duration, track_no=song.track_number, track_total=song.tracks_count,
        disc_no=song.disc_number, date=song.date or None, cover_url=song.cover_url or None,
        isrc=song.isrc or None, explicit=song.explicit,
    )


class SpotifySource:
    name = "spotify"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._client: Any = None

    def matches(self, url: str) -> bool:
        return _URL.match(url) is not None

    def resolve(self, url: str) -> Collection:
        found = _URL.match(url)
        assert found
        kind, item_id = found.groups()
        url = f"https://open.spotify.com/{kind}/{item_id}"
        try:
            self._connect()
            if kind == "track":
                track = self._full_track(url)
                return Collection(track.label, [track], False, self.name)
            if kind == "album":
                from spotdl.types.album import Album as Group
            else:
                from spotdl.types.playlist import Playlist as Group
            info, songs = Group.get_metadata(url)
        except Exception as exc:
            failure = describe(exc)
            if failure.kind == NETWORK:
                raise failure from exc
            raise DownloadFailure(
                f"Spotify did not return this {kind}. Check that the link is right "
                "and that it is public."
            ) from exc
        if not songs:
            raise DownloadFailure(f"This Spotify {kind} has no playable tracks")
        tracks = [_to_track(song) for song in songs]
        cover = info.get("cover_url") or (tracks[0].cover_url if kind == "album" else None)
        return Collection(info["name"], tracks, True, self.name, cover)

    def complete(self, track: Track) -> Track:
        if track.album and track.cover_url and track.artist_ids:
            return track
        return self._full_track(track.url)

    def _connect(self) -> Any:
        with self._lock:
            if self._client is None:
                from spotdl.utils.spotify import SpotifyClient
                self._client = SpotifyClient.init(client_id="", client_secret="", no_cache=True)
            return self._client

    @lru_cache(maxsize=256)  # tracks of one playlist often share albums
    def _album(self, album_id: str) -> dict[str, Any]:
        return self._connect().album(album_id)

    def _full_track(self, url: str) -> Track:
        # Every call of the client opens its own session, so this runs in parallel.
        raw = self._connect().track(url)
        album = self._album(raw["album"]["id"])
        images = album.get("images") or []
        return Track(
            title=raw["name"], url=url, artists=[artist["name"] for artist in raw["artists"]],
            album=album["name"], album_artist=album["artists"][0]["name"],
            duration=raw["duration_ms"] / 1000, track_no=raw["track_number"],
            track_total=album["total_tracks"], disc_no=raw["disc_number"],
            date=album["release_date"],
            cover_url=max(images, key=lambda i: i["width"] * i["height"])["url"] if images else None,
            explicit=raw.get("explicit"),
            artist_ids=[artist["id"] for artist in raw["artists"] if artist.get("id")],
        )
