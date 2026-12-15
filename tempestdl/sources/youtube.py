"""YouTube and YouTube Music videos and playlists."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from tempestdl.core.errors import DownloadFailure
from tempestdl.core.models import Collection, Track
from tempestdl.pipeline import ytdlp

_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
_UNAVAILABLE = {"[Private video]", "[Deleted video]"}


class YouTubeSource:
    name = "youtube"

    def matches(self, url: str) -> bool:
        parts = urlparse(url)
        return parts.scheme in ("http", "https") and (parts.hostname or "") in _HOSTS

    def resolve(self, url: str) -> Collection:
        # A video opened from inside a playlist means that one video. Only a
        # playlist link queues the playlist.
        single = "v" in parse_qs(urlparse(url).query) or urlparse(url).hostname == "youtu.be"
        info = ytdlp.extract(url, extract_flat="in_playlist", noplaylist=single)
        if info.get("_type") != "playlist":
            track = self._track(info)
            return Collection(track.title, [track], False, self.name)
        tracks = [
            self._track(entry) for entry in info.get("entries") or []
            if entry and entry.get("id") and entry.get("title") not in _UNAVAILABLE
            and entry.get("ie_key", "Youtube") == "Youtube"
        ]
        if not tracks:
            raise DownloadFailure("This YouTube playlist has no playable videos")
        thumbnails = [t["url"] for t in info.get("thumbnails") or [] if t.get("url")]
        cover = thumbnails[-1] if thumbnails else tracks[0].cover_url  # sorted by size
        return Collection(info.get("title") or "YouTube Playlist", tracks, True, self.name, cover)

    def complete(self, track: Track) -> Track:
        return track  # refined from the download itself, see pipeline.audio

    @staticmethod
    def _track(info: dict) -> Track:
        uploader = info.get("channel") or info.get("uploader") or ""
        uploader = uploader.removesuffix(" - Topic")
        return Track(
            title=info.get("title") or info["id"],
            url=f"https://www.youtube.com/watch?v={info['id']}",
            artists=[uploader] if uploader else [],
            duration=info.get("duration"),
            cover_url=f"https://i.ytimg.com/vi/{info['id']}/hqdefault.jpg",
        )
