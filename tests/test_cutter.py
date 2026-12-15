"""Cutting local files: planning, the preview server and real FFmpeg runs."""

import cmath
import math
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from array import array

import pytest
from mediafile import Image, ImageType, MediaFile

from tempestdl.core import cuts, planner
from tempestdl.core.control import Cancelled
from tempestdl.core.engine import Engine
from tempestdl.core.models import Job, JobState
from tempestdl.core.settings import Settings, SettingsStore
from tempestdl.editor.media_server import MediaServer, byte_range
from tempestdl.editor.session import Session
from tempestdl.pipeline import ffmpeg

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg is not installed")
OPTIONS = planner.freeze(Settings())
LENGTH = 10  # seconds; second n plays a tone of (n + 1) * 300 Hz


# Planning ---------------------------------------------------------------

def test_check_parts():
    assert cuts.check_parts([[-1, 2], [3, 99], [5, 5.01]], 10) == [[0, 2], [3, 10]]
    for bad in ([], [[4, 4]], [[float("nan"), 3]], [[0, 0.2]] * 101):
        with pytest.raises(ValueError):
            cuts.check_parts(bad, 10)


def test_names_never_replace_a_file(tmp_path):
    source = tmp_path / "Song.mp3"
    (tmp_path / "Song (cut).mp3").touch()

    def names(separate, parts=((0, 1), (2, 3)), file=source, taken=()):
        job = cuts.plan(file, [list(p) for p in parts], separate, False, OPTIONS, taken)
        return [task.target.rsplit("\\", 1)[-1].rsplit("/", 1)[-1] for task in job.tasks]

    assert names(False) == ["Song (cut) (2).mp3"]
    assert names(False, taken=[str(tmp_path / "Song (cut) (2).mp3")]) == ["Song (cut) (3).mp3"]
    assert names(False, file=tmp_path / "Song (cut).mp3") == ["Song (cut) (2).mp3"]
    assert names(True) == ["Song (part 1).mp3", "Song (part 2).mp3"]
    assert names(True, parts=[(0, 1)]) == ["Song (cut) (2).mp3"]
    assert names(True, parts=[(0, 1)] * 12)[0] == "Song (part 01).mp3"


def test_cut_survives_a_restart(tmp_path):
    job = cuts.plan(tmp_path / "a.mkv", [[0, 1.5]], False, True, OPTIONS)
    copy = Job.from_dict(job.to_dict())
    assert copy.tasks[0].keep == [[0, 1.5]] and copy.tasks[0].target.endswith("a (cut).mp4")
    assert copy.title == "a (cut)"


# Preview server ---------------------------------------------------------

def test_byte_range():
    assert byte_range(None, 100) is None
    assert byte_range("bytes=0-", 100) == (0, 99)
    assert byte_range("bytes=10-19", 100) == (10, 19)
    assert byte_range("bytes=90-500", 100) == (90, 99)
    assert byte_range("bytes=-5", 100) == (95, 99)
    with pytest.raises(ValueError):
        byte_range("bytes=100-", 100)


def test_only_the_open_file_is_served(tmp_path):
    first, second = tmp_path / "a.mp3", tmp_path / "b.mp3"
    first.write_bytes(b"0123456789")
    second.write_bytes(b"second")
    server = MediaServer()
    old = server.share(first)
    request = urllib.request.Request(old, headers={"Range": "bytes=2-4"})
    with urllib.request.urlopen(request) as answer:
        assert (answer.status, answer.read()) == (206, b"234")
        assert answer.headers["Content-Range"] == "bytes 2-4/10"
    new = server.share(second)
    assert urllib.request.urlopen(new).read() == b"second"
    for address in (old, new.rsplit("/", 1)[0] + "/a.mp3", new + "/../a.mp3"):
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(address)


# Real cuts --------------------------------------------------------------

ENCODERS = {
    "mp3": ["-c:a", "libmp3lame", "-b:a", "320k"], "m4a": ["-c:a", "aac", "-b:a", "256k"],
    "flac": ["-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24"],
    "wav": ["-c:a", "pcm_s16le"], "opus": ["-c:a", "libopus"], "ogg": ["-c:a", "libvorbis"],
    "mp4": ["-c:a", "aac"], "webm": ["-c:a", "libopus"],
}
VIDEO = {"mp4": ["-c:v", "libx264", "-g", "250"], "webm": ["-c:v", "libvpx-vp9", "-cpu-used", "8"]}


def make(folder, kind):
    file = folder / f"It's a töne.{kind}"
    tone = f"aevalsrc='0.5*sin(2*PI*300*(1+floor(t))*t)':s=48000:d={LENGTH}"
    picture = ["-f", "lavfi", "-i", f"testsrc=s=320x180:r=25:d={LENGTH}"] if kind in VIDEO else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", tone, *picture,
                    *VIDEO.get(kind, []), *ENCODERS[kind], str(file)], check=True)
    return file


def tones(file):
    """Number of the loudest tone in each slice of 0.1 s."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(file), "-map", "0:a:0", "-ac", "1",
                          "-ar", "8000", "-f", "s16le", "-"], check=True, capture_output=True)
    assert not raw.stderr, raw.stderr
    samples = array("h", raw.stdout)

    def strength(piece, number):
        step = -2j * math.pi * 300 * (number + 1) / 8000
        return abs(sum(value * cmath.exp(step * i) for i, value in enumerate(piece)))

    return [max(range(LENGTH), key=lambda n: strength(samples[at:at + 800], n))
            for at in range(0, len(samples) - 799, 800)]


@pytest.fixture
def engine(tmp_path):
    return Engine(SettingsStore(tmp_path / "s.json"), tmp_path / "q.json", tmp_path / "temp")


def cut(engine, file, parts, separate=False):
    video = file.suffix[1:] in VIDEO
    job = engine.add_cut(file, parts, separate, video)
    end = time.monotonic() + 60
    while not job.settled and time.monotonic() < end:
        time.sleep(0.02)
    assert job.state is JobState.DONE, [task.error for task in job.tasks]
    return [engine.file_of(task.id) for task in job.tasks]


@needs_ffmpeg
@pytest.mark.parametrize("kind", ENCODERS)
def test_removes_exactly_the_segments(tmp_path, engine, kind):
    source = make(tmp_path, kind)
    before = source.read_bytes()
    # Removed: the seconds 0-1, 3-5 and 8-10
    result, = cut(engine, source, [[1, 3], [5, 8]])
    assert source.read_bytes() == before
    assert ffmpeg.probe(result)["duration"] == pytest.approx(5, abs=0.08)
    heard = tones(result)
    wrong = [i for i, tone in enumerate(heard) if tone != [1, 2, 5, 6, 7][min(4, i // 10)]]
    assert all(i % 10 in (0, 9) for i in wrong) and len(wrong) <= 5, heard
    if kind in VIDEO:
        assert set(ffmpeg.probe(result)["streams"]) == {"audio", "video"}


@needs_ffmpeg
@pytest.mark.parametrize("kind", ["mp3", "m4a", "flac", "mp4"])
def test_separate_files(tmp_path, engine, kind):
    results = cut(engine, make(tmp_path, kind), [[2, 4], [7, 8.5]], separate=True)
    assert [round(ffmpeg.probe(r)["duration"], 1) for r in results] == [2.0, 1.5]
    assert tones(results[0])[5] == 2 and tones(results[1])[5] == 7


@needs_ffmpeg
@pytest.mark.parametrize("kind", ["mp3", "m4a", "flac", "opus"])
def test_tags_and_cover_are_kept(tmp_path, engine, kind):
    source, cover = make(tmp_path, kind), tmp_path / "c.png"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=32x32",
                    "-frames:v", "1", str(cover)], check=True)
    media = MediaFile(str(source))
    media.update({"title": "Tone", "artist": "Me", "album": "Tests", "year": 2024, "isrc": "X1",
                  "images": [Image(cover.read_bytes(), type=ImageType.front)]})
    media.save()
    assert "video" not in ffmpeg.probe(source)["streams"]  # a cover does not make it a video
    joined, = cut(engine, source, [[0, 4]])
    new = MediaFile(str(joined))
    assert (new.title, new.artist, new.album, new.year, new.isrc) == ("Tone", "Me", "Tests", 2024, None)
    assert new.art == cover.read_bytes()
    second = MediaFile(str(cut(engine, source, [[0, 2], [3, 4]], separate=True)[1]))
    assert (second.title, second.track, second.tracktotal) == ("Tone (Part 2)", 2, 2)


@needs_ffmpeg
def test_flac_keeps_its_depth(tmp_path, engine):
    result, = cut(engine, make(tmp_path, "flac"), [[1, 2]])
    assert MediaFile(str(result)).bitdepth == 24


@needs_ffmpeg
def test_missing_file_fails_readably(tmp_path, engine):
    job = engine.add_cut(tmp_path / "gone.mp3", [[0, 1]], False, False)
    end = time.monotonic() + 5
    while not job.settled and time.monotonic() < end:
        time.sleep(0.02)
    assert "does not exist" in job.tasks[0].error


@needs_ffmpeg
def test_session(tmp_path):
    server = MediaServer()
    session = Session(make(tmp_path, "webm"), server, tmp_path / "temp")
    about = session.describe()
    assert about["video"] and about["duration"] == pytest.approx(LENGTH, abs=0.1)
    peaks = session.waveform()
    assert len(peaks) == pytest.approx(LENGTH * 20, abs=3) and 40 < max(peaks) < 60
    address = session.make_preview()
    assert address != about["url"] and len(urllib.request.urlopen(address).read()) > 1000
    session.close()
    assert not list((tmp_path / "temp").iterdir())
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(address)
    with pytest.raises(Cancelled):
        session.waveform()
