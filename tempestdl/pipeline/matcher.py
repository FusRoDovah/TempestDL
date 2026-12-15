"""Finds exactly the recording of a Spotify track on YouTube Music.

Every candidate has to pass all checks in `reject_reason`: same title, same
version (live, remix, edit, ...), same artist and same length. Only official
uploads count, never re-uploads by other users. If nothing passes, the track
fails with an explanation instead of downloading something similar.

Independent artists often publish a song only on their own YouTube channel.
Such a video counts as official once `owns_channel` has proof for the channel.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from typing import Any, Iterator

from tempestdl.core.errors import BLOCKED, DownloadFailure, describe
from tempestdl.core.models import Track
from tempestdl.pipeline import ytdlp

log = logging.getLogger(__name__)

AUDIO = "MUSIC_VIDEO_TYPE_ATV"  # the audio the label delivers, as on Spotify
USER_VIDEO = "MUSIC_VIDEO_TYPE_UGC"
OWN_CHANNEL = "own_channel"     # a USER_VIDEO from the channel of the artist
OFFICIAL_VIDEOS = {"MUSIC_VIDEO_TYPE_OMV", "MUSIC_VIDEO_TYPE_OFFICIAL_SOURCE_MUSIC"}

# Allowed difference in seconds. YouTube rounds up and Spotify down, so one
# second apart is normal. Music videos often carry another cut: be stricter.
MAX_GAP = {AUDIO: 3, **dict.fromkeys(OFFICIAL_VIDEOS, 2), OWN_CHANNEL: 2}

# Words that mark another recording when they appear in an addition to the title.
_VERSION_WORDS = {
    "live", "remix", "mix", "rmx", "acoustic", "unplugged", "instrumental", "karaoke", "cover",
    "demo", "edit", "extended", "sped", "slowed", "nightcore", "reverb", "piano", "orchestral",
    "orchestra", "symphonic", "version", "ver", "rework", "bootleg", "mashup", "dub", "vip",
    "acapella", "cappella", "session", "sessions", "take", "alternate", "alternative", "reprise",
    "stripped", "8d", "tv", "short", "rerecorded", "clean", "tribute",
}
_NEUTRAL = re.compile(r"\b(?:original|album|single|full|explicit)\s+(?:version|mix|ver)\b")
_FEATURING = re.compile(r"\b(?:feat|ft|featuring|with)\b")
_ORIGIN = re.compile(r"^from\b|\b(?:soundtrack|ost|theme|opening|ending)\b")
_ADDITION = re.compile(r"[(\[（【]([^)\]）】]*)[)\]）】]|\s+[-–—]\s+(.+)$")
_INLINE_FEATURING = re.compile(r"\s(?:feat\.?|ft\.?|featuring)\s.*$", re.IGNORECASE)


# Words that only describe the video. "Cover" is one of them when the artist of
# the Spotify track sings it: then the cover is the recording we look for.
_LABEL_WORDS = {
    "official", "original", "animated", "animation", "music", "lyric", "lyrics", "video", "mv",
    "pv", "audio", "visualizer", "visualiser", "hd", "hq", "4k", "song", "full", "cover",
    "covered", "by", "vtuber", "new",
}
_VIDEO_SUFFIX = re.compile(
    r"\s+(?:(?:official|original|animated|full)\s+)*(?:(?:music|lyrics?)\s+)?"
    r"(?:video|mv|pv|audio|visuali[sz]er)\s*$", re.IGNORECASE)
_BRACKETS = re.compile(r"[(\[（【「『]([^)\]）】」』]*)[)\]）】」』]")
_SEPARATOR = re.compile(r"\s+[-–—/|]+\s+|\s*[/／|｜]{2,}\s*|\s*[「」『』]\s*")
_FAN_WORDS = {"fan", "fans", "fanclub", "clip", "clips", "archive", "archives", "lyrics", "subs",
              "reacts", "reaction", "reactions", "covers", "karaoke", "unofficial", "tribute"}


def normalize(text: str) -> str:
    """Letters and digits of any script in lower case, without accents."""
    text = unicodedata.normalize("NFKD", text.casefold().replace("&", " and "))
    text = "".join(c for c in text if not unicodedata.combining(c) or "\u3099" <= c <= "\u309a")
    text = re.sub(r"['’‘`´]", "", unicodedata.normalize("NFC", text))
    return re.sub(r"[\W_]+", " ", text).strip()


@dataclass(frozen=True)
class Title:
    base: str
    version: frozenset[str]   # all words of additions that name another version
    other: frozenset[str]     # additions of unknown meaning, e.g. "yn country"
    remastered: bool

    @classmethod
    def parse(cls, text: str) -> Title:
        words: set[str] = set()
        other: set[str] = set()
        remastered = False
        for match in _ADDITION.finditer(text):
            addition = normalize(match.group(1) or match.group(2) or "")
            remastered |= "remaster" in addition
            addition = _NEUTRAL.sub("", addition)
            if _FEATURING.match(addition) or not addition.strip():
                continue
            if _VERSION_WORDS & set(addition.split()):
                words |= set(addition.split())
            elif "remaster" not in addition and not _ORIGIN.search(addition):
                other.add(addition)
        base = normalize(_INLINE_FEATURING.sub("", _ADDITION.sub("", text)))
        return cls(base or normalize(text), frozenset(words), frozenset(other), remastered)


@dataclass(frozen=True)
class Candidate:
    video_id: str
    title: str
    artists: tuple[str, ...]
    album: str
    duration: int
    explicit: bool | None
    kind: str

    @classmethod
    def read(cls, raw: dict[str, Any], album: str = "") -> Candidate | None:
        if not raw.get("videoId") or not raw.get("duration_seconds"):
            return None
        found = raw.get("album")
        name = found.get("name") if isinstance(found, dict) else found
        return cls(raw["videoId"], raw.get("title") or "",
                   tuple(a["name"] for a in raw.get("artists") or [] if a.get("name")),
                   name or album, int(raw["duration_seconds"]), raw.get("isExplicit"),
                   raw.get("videoType") or "")


@dataclass(frozen=True)
class Match:
    url: str
    label: str


def video_title(track: Track, found: Candidate) -> str:
    """Title of a video without artist names and labels like "Official Video"."""
    def unlabel(match: re.Match[str]) -> str:
        words = set(normalize(match.group(1)).split())
        return " " if words and words <= _LABEL_WORDS else match.group(0)

    text = _VIDEO_SUFFIX.sub("", _BRACKETS.sub(unlabel, found.title)).strip()
    names = {normalize(name) for name in (*track.artists, *found.artists)}
    parts = [part.strip() for part in _SEPARATOR.split(text) if part and part.strip()]
    kept = []
    for part in parts:
        name = normalize(_ADDITION.sub("", part))
        is_artist = name in names or (_names_artist(track, name) and any(
            f" {name} " in f" {full} " for full in names))
        if not is_artist and not set(normalize(part).split()) <= _LABEL_WORDS:
            kept.append(part)
    return " - ".join(kept) or found.title


def _names_artist(track: Track, text: str) -> bool:
    """Whether `text` contains the main artist as whole words."""
    name = normalize(track.artists[0]) if track.artists else ""
    return bool(name) and f" {name} " in f" {normalize(text)} "


def _alike(left: str, right: str) -> bool:
    """Equal, or different only by a typo. Numbers have to be the same."""
    if left == right:
        return True
    if re.findall(r"\d+", left) != re.findall(r"\d+", right) or min(len(left), len(right)) < 8:
        return False
    return SequenceMatcher(None, left, right, autojunk=False).ratio() >= 0.93


def _all_words(text: str) -> str:
    """The title including additions, but without featured artists."""
    text = _ADDITION.sub(lambda match: " " if _FEATURING.match(
        normalize(match.group(1) or match.group(2) or "")) else match.group(0), text)
    return normalize(_INLINE_FEATURING.sub("", text))


def _same_title(track: Track, wanted: Title, found: Title, text: str) -> bool:
    if _alike(wanted.base, found.base):
        return True
    # "Cry For Me WA WA WA" and "Cry For Me (WA WA WA)"
    if _all_words(track.title) == _all_words(text):
        return True
    # "アイドル - Idol": titles given in two languages
    return wanted.base in (normalize(part) for part in re.split(r"\s+[-–—/|]\s+", text))


def _same_version(wanted: Title, found: Title) -> bool:
    if wanted.version == found.version:
        return True
    if wanted.version & _VERSION_WORDS != found.version & _VERSION_WORDS:
        return False
    # Both are e.g. remixes. Fillers may differ, the remixer may not.
    common = len(wanted.version & found.version)
    return common / min(len(wanted.version), len(found.version)) >= 0.75


def _same_artist(track: Track, found: Candidate) -> bool:
    ours = [normalize(name) for name in track.artists]
    theirs = [normalize(name) for name in found.artists]
    if any(_alike(a, b) for a in ours for b in theirs):
        return True
    # "Simon & Garfunkel" may be one name here and two names there.
    joined = f" {normalize(' & '.join(found.artists))} "
    return any(name and f" {name} " in joined for name in ours[:1])


def _other_performer(track: Track, found: Candidate) -> bool:
    """One artist was exchanged for another, e.g. same composer, other pianist."""
    ours = [normalize(name) for name in track.artists]
    theirs = [normalize(name) for name in found.artists]
    our_text = " ".join([normalize(track.title), *ours])
    their_text = " ".join([normalize(found.title), *theirs])
    missing = any(name not in their_text for name in ours)
    foreign = any(name not in our_text and not any(our in name for our in ours)
                  for name in theirs)
    return missing and foreign and not _other_script(track, found)


def _same_album(track: Track, found: Candidate) -> bool:
    if not track.album or not found.album:
        return False
    return Title.parse(track.album).base == Title.parse(found.album).base


def _other_script(track: Track, found: Candidate) -> bool:
    """Whether the artists are written in different alphabets (Yorushika, ヨルシカ)."""
    def latin(names: list[str] | tuple[str, ...]) -> bool:
        return any("a" <= c <= "z" for c in normalize(" ".join(names)))
    return latin(track.artists) != latin(found.artists)


def _gap(track: Track, found: Candidate) -> int:
    return abs(found.duration - int(track.duration or 0))


def reject_reason(track: Track, found: Candidate) -> str | None:
    """Why `found` is not the same recording as `track`, or None if it is."""
    if found.kind not in MAX_GAP:
        return "not an official upload"
    text = found.title if found.kind == AUDIO else video_title(track, found)
    wanted_title, found_title = Title.parse(track.title), Title.parse(text)
    if not _same_title(track, wanted_title, found_title, text):
        return "other title"
    if found.kind == OWN_CHANNEL:
        channel = " ".join(found.artists)
        if not _names_artist(track, channel) or _FAN_WORDS & set(normalize(channel).split()):
            return "other artist"
    elif not _same_artist(track, found):
        # In another script names cannot be compared, so the album has to prove
        # it. A single does not: covers are singles with the same title, too.
        album = Title.parse(found.album).base
        if not (_other_script(track, found) and _same_album(track, found)
                and album != found_title.base and _gap(track, found) <= 1):
            return "other artist"
    elif _other_performer(track, found):
        return "other performer"
    if not _same_version(wanted_title, found_title):
        return "other version"
    # A label like "(Night)" may mean anything: then only the same length counts.
    if found_title.other - wanted_title.other and _gap(track, found) > 1:
        return "other version"
    if _gap(track, found) > MAX_GAP[found.kind]:
        return f"length differs by {_gap(track, found)}s"
    return None


def _rank(track: Track, found: Candidate) -> float:
    """Order among candidates that all passed: which edition fits best."""
    ours = {normalize(name) for name in track.artists}
    theirs = {normalize(name) for name in found.artists}
    score = 40.0 * _same_album(track, found) + 30.0 * (found.kind == AUDIO)
    if track.explicit is not None and found.explicit is not None:
        score += 25.0 * (track.explicit == found.explicit)
    score += 5.0 * (Title.parse(track.title).remastered == Title.parse(found.title).remastered)
    score -= 25.0 * bool(Title.parse(found.title).other - Title.parse(track.title).other)
    score += 5.0 * len(ours & theirs) / max(1, len(ours))
    return score - 4.0 * _gap(track, found)


def choose(track: Track, candidates: list[Candidate]) -> Candidate | None:
    exact = [c for c in candidates if reject_reason(track, c) is None]
    return max(exact, key=lambda c: _rank(track, c), default=None)


def owns_channel(track: Track, info: dict[str, Any]) -> bool:
    """Proof that the uploader is the artist: verified, or linking to their Spotify page."""
    if info.get("channel_is_verified"):
        return True
    linked = re.findall(r"open\.spotify\.com/(?:intl-[\w-]+/)?artist/(\w+)",
                        info.get("description") or "")
    return bool(set(linked) & set(track.artist_ids[:1]))


def _from_own_channel(track: Track, seen: list[Candidate]) -> Candidate | None:
    # The name alone proves nothing, so only plausible videos are looked up.
    videos = dict.fromkeys(replace(c, kind=OWN_CHANNEL) for c in seen if c.kind == USER_VIDEO)
    plausible = [c for c in videos if reject_reason(track, c) is None]
    for video in sorted(plausible, key=lambda c: -_rank(track, c))[:4]:
        try:
            info = ytdlp.extract(f"https://www.youtube.com/watch?v={video.video_id}")
        except Exception as exc:
            failure = describe(exc)
            if failure.retryable or failure.kind == BLOCKED:
                raise
            continue  # private or removed
        if owns_channel(track, info):
            return video
    return None


def _searches(client: Any, track: Track) -> Iterator[list[Candidate]]:
    """Batches of candidates, from most to least likely to contain the track."""
    def read(items: list[dict[str, Any]], album: str = "") -> list[Candidate]:
        return [c for item in items if (c := Candidate.read(item, album))]

    plain = re.sub(r"\s+", " ", _ADDITION.sub("", track.title)).strip() or track.title
    queries = dict.fromkeys((f"{' '.join(track.artists)} {track.title}",
                             f"{track.artists[0] if track.artists else ''} {plain}".strip()))
    for query in queries:
        yield read(client.search(query, filter="songs", limit=40))
    if track.album:
        owner = track.album_artist or (track.artists or [""])[0]
        for hit in client.search(f"{owner} {track.album}", filter="albums", limit=10)[:5]:
            if hit.get("browseId") \
                    and Title.parse(hit.get("title") or "").base == Title.parse(track.album).base:
                album = client.get_album(hit["browseId"])
                yield read(album.get("tracks") or [], album.get("title") or "")
    yield read(client.search(next(iter(queries)), filter="videos", limit=20))


def find_match(track: Track) -> Match:
    """The exact recording. Raises DownloadFailure if there is none."""
    from ytmusicapi import YTMusic

    if not track.duration:
        raise DownloadFailure("Spotify gave no length for this track, so no match can be verified")
    client = YTMusic()
    best: Candidate | None = None
    seen: list[Candidate] = []
    for batch in _searches(client, track):
        seen += batch
        best = choose(track, seen)
        # Another search can only improve on the edition, e.g. clean or explicit.
        if best and (best.kind == AUDIO and (_same_album(track, best) or len(seen) > 60)):
            break
    best = best or _from_own_channel(track, seen)
    if best:
        log.info("Match for %s: %s - %s [%s] %ds (wanted %ds) %s", track.label,
                 ", ".join(best.artists), best.title, best.album, best.duration,
                 int(track.duration), best.video_id)
        details = ", ".join(filter(None, [best.album, f"{best.duration // 60}:{best.duration % 60:02}"]))
        return Match(f"https://music.youtube.com/watch?v={best.video_id}",
                     f"{', '.join(best.artists)} - {best.title} ({details})")

    reasons = {c: reject_reason(track, c) for c in seen}
    near = [c for c in seen if reasons[c] not in ("other title", "not an official upload")]
    if near:
        closest = min(near, key=lambda c: _gap(track, c))
        raise DownloadFailure(f'No exact match on YouTube Music. Closest: "{closest.title}" by '
                              f"{', '.join(closest.artists) or 'unknown'} ({reasons[closest]})")
    raise DownloadFailure("This track is not available on YouTube Music")
