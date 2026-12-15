"""Reading a Spotify profile and queuing the chosen playlists."""

import pytest

from tempestdl.core.errors import DownloadFailure
from tempestdl.sources import find_source, spotify_profile


class Answer:
    def __init__(self, response, status=200):
        self.response, self.status_code, self.fail = response, status, status != 200


@pytest.mark.parametrize("url, expected", [
    ("https://open.spotify.com/user/31abc?si=12", True),
    ("https://open.spotify.com/intl-de/user/some.name%20x/playlists", True),
    ("spotify:user:me", True),
    ("https://open.spotify.com/user/me/playlist/37i9dQZF1DXcBWIGoYBM5M", False),
    ("spotify:user:me:playlist:37i9dQZF1DXcBWIGoYBM5M", False),
    ("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M", False),
    ("https://example.com/user/me", False),
])
def test_profile_links(url, expected):
    assert spotify_profile.matches(url) is expected


def playlist(number, owner="me"):
    return {"uri": f"spotify:playlist:{number}", "name": f"List {number}",
            "owner_uri": f"spotify:user:{owner}", "owner_name": owner}


def serve(monkeypatch, total, status=200):
    asked = []

    class Client:
        def get(self, url, **_):
            asked.append(url)
            if "/playlists?" not in url:
                return Answer({"uri": "spotify:user:me", "name": "Me"}, status)
            first = int(url.split("offset=")[1].split("&")[0])
            items = [playlist(n, "me" if n else "other") for n in range(first, min(total, first + 200))]
            return Answer({"public_playlists": items, "total_public_playlists_count": total})

    monkeypatch.setattr(spotify_profile, "_client", Client())
    return asked


def test_reads_all_pages(monkeypatch):
    asked = serve(monkeypatch, 450)
    profile = spotify_profile.read("https://open.spotify.com/user/a%20b?si=1")
    assert profile["name"] == "Me" and len(profile["playlists"]) == 450
    assert len(asked) == 4 and all("/profile/a%20b" in url for url in asked)
    assert [p["owner"] for p in profile["playlists"][:2]] == ["other", ""]
    assert find_source(profile["playlists"][0]["url"]).name == "spotify"


@pytest.mark.parametrize("total, status, message", [(0, 200, "no public"), (1, 404, "not exist"),
                                                    (1, 500, "try again")])
def test_readable_failures(monkeypatch, total, status, message):
    serve(monkeypatch, total, status)
    with pytest.raises(DownloadFailure, match=message):
        spotify_profile.read("spotify:user:me")
