"""A Spotify track must only ever match its own recording."""

import pytest

from tempestdl.core.models import Track
from tempestdl.pipeline import matcher
from tempestdl.pipeline.matcher import AUDIO, OWN_CHANNEL, Candidate, choose, reject_reason

VIDEO = "MUSIC_VIDEO_TYPE_OMV"
FAN = "MUSIC_VIDEO_TYPE_UGC"


def track(title, *artists, album="Album", duration=200.5, **more):
    return Track(title, "u", list(artists), album=album, duration=duration, **more)


def found(title, *artists, album="Album", duration=201, explicit=False, kind=AUDIO, vid="x"):
    return Candidate(vid, title, artists, album, duration, explicit, kind)


@pytest.mark.parametrize("wanted, candidate", [
    (track("Creep", "Radiohead"), found("Creep", "Radiohead")),
    (track("About A Girl - Live", "Nirvana"), found("About A Girl (Live)", "Nirvana")),
    (track("Dreams - 2004 Remaster", "Fleetwood Mac"), found("Dreams", "Fleetwood Mac")),
    (track("Get Lucky (feat. Pharrell Williams)", "Daft Punk", "Pharrell Williams"),
     found("Get Lucky", "Daft Punk")),
    (track("Levels - Skrillex Remix", "Avicii", "Skrillex"), found("Levels (Skrillex Remix)", "Avicii")),
    (track("アイドル", "YOASOBI"), found("アイドル - Idol", "YOASOBI")),
    (track("Shallow - Album Version", "Lady Gaga"), found("Shallow", "Lady Gaga")),
    (track("Cry For Me WA WA WA", "Ironmouse", "Bubi"),
     found("Cry For Me (WA WA WA) (feat. Bubi)", "Ironmouse")),
    (track("Don’t Stop", "Beyoncé"), found("Don't Stop", "Beyonce")),
    (track("言って。", "Yorushika", album="夏草が邪魔をする"), found("言って。", "ヨルシカ", album="夏草が邪魔をする")),
])
def test_same_recording(wanted, candidate):
    assert reject_reason(wanted, candidate) is None


@pytest.mark.parametrize("wanted, candidate, reason", [
    (track("Creep", "Radiohead"), found("Creep (Acoustic)", "Radiohead"), "other version"),
    (track("Creep - Live", "Radiohead"), found("Creep", "Radiohead"), "other version"),
    (track("Levels - Skrillex Remix", "Avicii"), found("Levels (Cazzette Remix)", "Avicii"), "other version"),
    (track("Love Story", "Taylor Swift"), found("Love Story (Taylor's Version)", "Taylor Swift"), "other version"),
    (track("Creep", "Radiohead"), found("Creep (sped up)", "Radiohead"), "other version"),
    (track("Creep", "Radiohead"), found("Creep", "Radiohead", duration=206), "length differs by 6s"),
    (track("Creep", "Radiohead"), found("Creep", "Radiohead", kind=VIDEO, duration=204), "length differs by 4s"),
    (track("Creep", "Radiohead"), found("Creep", "Radiohead", kind=FAN), "not an official upload"),
    (track("The Wall, Pt. 1", "Pink Floyd"), found("The Wall, Pt. 2", "Pink Floyd"), "other title"),
    (track("Cry For Me WA WA WA", "Ironmouse"),
     found("Cry For Me (WA WA WA) [Russian Cover]", "Ironmouse"), "other title"),
    # Cover singles copy title, album name and length of the original.
    (track("the cure", "Olivia Rodrigo", album="the cure"),
     found("the cure", "The Dreamer Piano", album="the cure"), "other artist"),
    (track("アイドル", "YOASOBI", album="アイドル"),
     found("アイドル", "歌ってみた", album="アイドル"), "other artist"),
    (track("Moonlight Sonata", "Beethoven", "Daniel Barenboim"),
     found("Moonlight Sonata", "Beethoven", "Lang Lang"), "other performer"),
])
def test_other_recording(wanted, candidate, reason):
    assert reject_reason(wanted, candidate) == reason


def test_best_edition_wins():
    wanted = track("Without Me", "Eminem", album="The Eminem Show", explicit=True)
    options = [found("Without Me", "Eminem", album="Hits", explicit=True, vid="hits"),
               found("Without Me", "Eminem", album="The Eminem Show", explicit=False, vid="clean"),
               found("Without Me", "Eminem", album="The Eminem Show", explicit=True, vid="right"),
               found("Without Me", "Eminem", album="", kind=VIDEO, vid="video")]
    assert choose(wanted, options).video_id == "right"
    assert choose(wanted, [found("Without Me (Live)", "Eminem")]) is None


@pytest.mark.parametrize("wanted, candidate", [
    (track("delulu", "NESYA"), found("NESYA - delulu (Official Music Video)", "NESYA", kind=VIDEO)),
    (track("アイドル", "YOASOBI"), found("YOASOBI「アイドル」 Official Music Video", "YOASOBI", kind=VIDEO)),
    (track("delulu", "nihmune"),
     found("「Cover」Delulu Animated Music Video", "Akuma Nihmune Ch", kind=OWN_CHANNEL)),
    (track("CPR", "nihmune"), found("CPR - Akuma Nihmune (Cover)", "Akuma Nihmune Ch", kind=OWN_CHANNEL)),
    (track("Odoriko", "nihmune"), found("【Original MV】Odoriko", "Akuma Nihmune Ch", kind=OWN_CHANNEL)),
])
def test_video_titles(wanted, candidate):
    assert reject_reason(wanted, candidate) is None


@pytest.mark.parametrize("title, channel, reason", [
    ("nihmune - delulu (SLOWED + REVERB)", "Nihmune", "other version"),
    ("nihmune - delulu", "bliss of future", "other artist"),
    ("nihmune - delulu", "Nihmune Clips", "other artist"),
    ("Michi Reacts to Numi's「Cover」Delulu", "Akuma Nihmune Ch", "other title"),
    ("delulu (Live)", "Akuma Nihmune Ch", "other version"),
])
def test_own_channel_is_still_strict(title, channel, reason):
    assert reject_reason(track("delulu", "nihmune"), found(title, channel, kind=OWN_CHANNEL)) == reason


@pytest.mark.parametrize("info, accepted", [
    ({"channel_is_verified": True}, True),
    ({"description": "spotify - https://open.spotify.com/artist/abc123?si=1"}, True),
    ({"description": "https://open.spotify.com/intl-de/artist/abc123"}, True),
    ({"description": "https://open.spotify.com/artist/other"}, False),
    ({}, False),
])
def test_user_videos_need_proof_of_the_channel(monkeypatch, info, accepted):
    monkeypatch.setattr(matcher.ytdlp, "extract", lambda url: info)
    wanted = track("delulu", "nihmune", artist_ids=["abc123"])
    video = found("delulu", "Nihmune Ch", kind=FAN)
    assert (matcher._from_own_channel(wanted, [video]) is not None) == accepted


def test_a_block_is_not_reported_as_a_missing_song(monkeypatch):
    def blocked(url):
        raise Exception("ERROR: [youtube] x: Sign in to confirm you’re not a bot")

    monkeypatch.setattr(matcher.ytdlp, "extract", blocked)
    video = found("Delulu", "Akuma Nihmune Ch", album="", duration=142, kind=FAN)
    with pytest.raises(Exception, match="not a bot"):
        matcher._from_own_channel(track("delulu", "nihmune", duration=142), [video])
