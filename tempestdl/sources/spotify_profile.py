"""Lists the public playlists of a Spotify profile, without login."""

from __future__ import annotations

import re
import threading
from typing import Any
from urllib.parse import quote, unquote

from tempestdl.core.errors import NETWORK, DownloadFailure, describe

# https://open.spotify.com/user/<name>/playlist/<id> is a playlist, not a profile.
_URL = re.compile(
    r"^(?:https?://open\.spotify\.com/(?:intl-[\w-]+/)?user/|spotify:user:)"
    r"([^/?#:\s]+)/?(?:playlists/?)?(?:[?#].*)?$"
)
_API = "https://spclient.wg.spotify.com/user-profile-view/v3/profile/"
_PAGE = 200

_lock = threading.Lock()
_client: Any = None


def matches(url: str) -> bool:
    return _URL.match(url.strip()) is not None


def read(url: str) -> dict[str, Any]:
    """Name of the profile and its public playlists: url, name, owner and image."""
    found = _URL.match(url.strip())
    if not found:
        raise DownloadFailure("This is not a link to a Spotify profile")
    user = quote(unquote(found.group(1)), safe="")
    with _lock:
        about = _get(f"{user}?playlist_limit=0&artist_limit=0&episode_limit=0")
        playlists: dict[str, dict[str, Any]] = {}
        offset, total = 0, 1
        while offset < total:
            page = _get(f"{user}/playlists?offset={offset}&limit={_PAGE}")
            items = page.get("public_playlists") or []
            for item in items:
                kind, _, item_id = item.get("uri", "").rpartition(":")
                if kind == "spotify:playlist" and item_id:
                    owned = item.get("owner_uri") == about.get("uri")
                    playlists[item_id] = {
                        "url": f"https://open.spotify.com/playlist/{item_id}",
                        "name": item.get("name") or "Untitled playlist",
                        "owner": "" if owned else item.get("owner_name") or "",
                        "image": item.get("image_url") or "",
                    }
            total = page.get("total_public_playlists_count") or 0
            offset += _PAGE
    if not playlists:
        raise DownloadFailure("This profile shows no public playlists. "
                              "In Spotify, add them to your profile first.")
    return {"name": about.get("name") or unquote(user), "playlists": list(playlists.values())}


def _get(path: str) -> dict[str, Any]:
    global _client
    try:
        if _client is None:
            from spotapi.client import BaseClient
            from spotapi.http.request import TLSClient
            _client = BaseClient(client=TLSClient("chrome120", "", auto_retries=2)).client
        answer = _client.get(_API + path, authenticate=True, headers={"Accept": "application/json"})
    except Exception as exc:
        _client = None  # its session may be the problem
        failure = describe(Exception(f"{exc} {getattr(exc, 'error', '')}"))
        if failure.kind == NETWORK:
            raise failure from exc
        raise DownloadFailure("Spotify did not answer. Please try again later.") from exc
    if answer.status_code == 404:
        raise DownloadFailure("This Spotify profile does not exist")
    if answer.fail or not isinstance(answer.response, dict):
        raise DownloadFailure("Spotify did not return this profile. Please try again later.")
    return answer.response
