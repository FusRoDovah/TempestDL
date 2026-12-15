"""Planning, settings, names, errors and metadata rules."""

import pytest

from tempestdl.core import paths, planner
from tempestdl.core.errors import BLOCKED, NETWORK, describe
from tempestdl.core.models import Collection, Job, TaskKind, Track
from tempestdl.core.settings import Settings, SettingsStore, validate
from tempestdl.pipeline.audio import refine
from tempestdl.pipeline.beets_fixer import adds_version, clean_title
from tempestdl.sources import find_source


def make_job(mode, found, **changes):
    settings = Settings(music_dir="C:/M", video_dir="C:/V", **changes)
    job = Job("url", mode, planner.freeze(settings))
    planner.plan(job, found)
    return job


def targets(job):
    return [task.target.replace("\\", "/") for task in job.tasks]


def songs(*titles, provider="spotify", playlist=True):
    return Collection("My: List", [Track(t, "u", ["A"]) for t in titles], playlist, provider)


def test_spotify_playlist_gets_its_own_folder_and_unique_names():
    job = make_job("music", songs("One", "one", "Two"))
    assert targets(job) == ["C:/M/My_ List/A - One.flac", "C:/M/My_ List/A - one (2).flac",
                            "C:/M/My_ List/A - Two.flac"]


def test_flat_folder_and_mp3():
    job = make_job("music", songs("One"), playlist_folder=False, audio_quality="MP3 320kbps")
    assert targets(job) == ["C:/M/A - One.mp3"]


@pytest.mark.parametrize("mode, split, expected", [
    ("Video + Audio", True, ["C:/V/Clip.mp4", "C:/V/Audio/Clip.flac"]),
    ("Video + Audio", False, ["C:/V/Clip.mp4"]),
    ("Video Only", True, ["C:/V/Clip.mp4", "C:/V/Audio/Clip.flac"]),
    ("Audio Only", True, ["C:/V/Audio/Clip.flac"]),
    ("Audio Only", False, ["C:/V/Clip.flac"]),
])
def test_youtube_stream_modes(mode, split, expected):
    job = make_job("youtube", songs("Clip", provider="youtube", playlist=False),
                   stream_mode=mode, split_audio=split)
    assert targets(job) == expected


def test_youtube_link_in_music_mode_is_audio():
    job = make_job("music", songs("Clip", provider="youtube", playlist=False))
    assert [task.kind for task in job.tasks] == [TaskKind.YT_AUDIO]


@pytest.mark.parametrize("raw, safe", [
    ("../../evil", ".._.._evil"), ("CON", "_CON"), ("a/b:c?", "a_b_c_"), ("dots...", "dots"),
    ("..", "untitled"), ("", "untitled"), ("東京 ☆", "東京 ☆"),
])
def test_safe_name(raw, safe):
    assert paths.safe_name(raw) == safe


@pytest.mark.parametrize("url, name", [
    ("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=1", "spotify"),
    ("https://open.spotify.com/intl-de/track/4cOdK2wGLETKBW3PvgPWqT", "spotify"),
    ("spotify:album:5Z9iiGl2FcIfa3BMiv6OIw", "spotify"),
    ("https://youtu.be/jNQXAC9IVRw", "youtube"),
    ("https://music.youtube.com/playlist?list=PL1", "youtube"),
])
def test_source_detection(url, name):
    assert find_source(url).name == name


@pytest.mark.parametrize("url", ["", "file:///C:/x", "https://youtube.com.evil.net/watch?v=1",
                                 "https://open.spotify.com/artist/1"])
def test_unsupported_links(url):
    with pytest.raises(Exception, match="not supported"):
        find_source(url)


def test_settings_validation_and_recovery(tmp_path):
    file = tmp_path / "settings.json"
    file.write_text('{"max_parallel": 99, "audio_quality": "WAV", "gone": 1, "split_audio": false}')
    settings = SettingsStore(file).get()
    assert (settings.max_parallel, settings.audio_quality, settings.split_audio) \
        == (8, "FLAC 24-bit", False)
    for key, value in [("nope", 1), ("music_dir", "relative"), ("advanced", "yes")]:
        with pytest.raises(ValueError):
            validate(key, value)
    assert Settings(rate_value=8, rate_unit="Mbps").rate_bytes == 1_000_000


def test_errors_are_readable():
    assert describe(Exception("ERROR: [youtube] abc123XYZ_-: Private video")).args == ("Private video",)
    lost = describe(Exception("HTTPSConnectionPool: Read timed out"))
    assert lost.kind == NETWORK and lost.retryable
    assert describe(Exception("HTTP Error 403: Forbidden")).retryable
    for text in ("ERROR: [youtube] abc123XYZ_-: Sign in to confirm you’re not a bot. Use --cookies",
                 "Unable to download webpage: HTTP Error 429: Too Many Requests",
                 "Server returned HTTP 429: Too Many Requests."):
        assert describe(Exception(text)).kind == BLOCKED
    assert describe(Exception("Sign in to confirm your age")).kind != BLOCKED


@pytest.mark.parametrize("title, cleaned", [
    ("Get Lucky (feat. Pharrell Williams)", "Get Lucky"),
    ("Bohemian Rhapsody - Remastered 2011", "Bohemian Rhapsody"),
    ("Take on Me (Official Video)", "Take on Me"),
    ("Creep - Live", "Creep - Live"), ("Song (Acoustic)", "Song (Acoustic)"),
    ("With or Without You", "With or Without You"),
])
def test_clean_title(title, cleaned):
    assert clean_title(title) == cleaned


def test_other_versions_are_rejected():
    assert adds_version("Shallow", "Shallow (radio edit)")
    assert adds_version("Creep", "Creep - Live")
    assert not adds_version("Creep - Live", "Creep (live)")
    assert not adds_version("Shallow", "Shallow")


def test_refine_splits_video_titles():
    track = refine(Track("a-ha - Take On Me", "u", ["channel"]), {})
    assert (track.artist, track.title) == ("a-ha", "Take On Me")
    track = refine(Track("x - y", "u", ["c"]), {"track": "T", "artists": ["R"], "album": "L"})
    assert (track.artist, track.title, track.album) == ("R", "T", "L")
