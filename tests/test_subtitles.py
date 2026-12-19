"""Chapters and subtitles of videos."""

import json
import shutil
import subprocess

import pytest

from tempestdl.core import planner
from tempestdl.core.control import Cancelled, Control
from tempestdl.core.models import Task, TaskKind, Track
from tempestdl.core.settings import Settings
from tempestdl.pipeline import subtitles
from tempestdl.pipeline.base import Context, Subtitle, Transferred
from tempestdl.pipeline.video import VideoHandler

VTT = "WEBVTT\n\n00:00:00.500 --> 00:00:01.500\nHëllo ö\n"


def info(*languages, spoken="de"):
    return {"id": "x", "language": spoken, "subtitles": {
        code: [{"ext": "json3", "url": "j"}, {"ext": "vtt", "url": code, "name": code.upper()}]
        for code in languages}}


def test_spoken_language_and_english_come_first():
    found = subtitles.choose(info("ar", "en-GB", "de", "live_chat", "fr"))
    assert [language for language, _ in found] == ["de", "en-GB", "ar", "fr"]
    assert subtitles.choose({}) == []


@pytest.mark.parametrize("code, expected", [("en", "eng"), ("pt-BR", "por"), ("ckb", "ckb"), ("qq", "und")])
def test_iso_codes(code, expected):
    assert subtitles.iso_code(code) == expected


def test_a_missing_subtitle_does_not_matter(tmp_path, monkeypatch):
    monkeypatch.setattr(subtitles, "_PAUSE", 0)
    asked = []

    def download(file, target, headers):
        asked.append(file["url"])
        if file["url"] == "ar":
            raise Exception("HTTP Error 404: Not Found")
        if file["url"] == "fr":
            raise Exception("HTTP Error 429: Too Many Requests")
        target.write_text("WEBVTT\n" if file["url"] == "en" else VTT, encoding="utf-8")

    monkeypatch.setattr(subtitles.ytdlp, "download_file", download)
    found = subtitles.fetch(info("ar", "de", "en", "fr", "it"), tmp_path, Control())
    assert [(s.language, s.name) for s in found] == [("deu", "DE")]
    assert asked == ["de", "en", "ar", "fr"]  # stops when YouTube blocks
    cancelled = Control()
    cancelled.cancel()
    with pytest.raises(Cancelled):
        subtitles.fetch(info("de", "en"), tmp_path, cancelled)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg is not installed")
@pytest.mark.parametrize("advanced, broken", [(False, False), (True, False), (False, True)])
def test_finished_video_contains_both(tmp_path, advanced, broken):
    chapters = tmp_path / "chapters.txt"
    chapters.write_text(";FFMETADATA1\n" + "".join(
        f"[CHAPTER]\nTIMEBASE=1/1\nSTART={n}\nEND={n + 1}\ntitle=Part {n}\n" for n in range(3)))
    source = tmp_path / "media.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=160x90:d=3",
                    "-f", "lavfi", "-i", "sine=d=3", "-i", str(chapters), "-map_metadata", "2",
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-c:a", "aac", str(source)], check=True)
    found = []
    for code in ("deu", "eng"):
        file = tmp_path / f"{code}.vtt"
        if not broken:
            file.write_text(VTT, encoding="utf-8")
        found.append(Subtitle(file, code, f"Name {code}"))
    options = planner.freeze(Settings(advanced=advanced, video_codec="H.264"))
    task = Task(TaskKind.YT_VIDEO, Track("x", "u"), str(tmp_path / "out" / "Video.mp4"), False)
    VideoHandler().finish(Context(task, options, "youtube", tmp_path, None, None),
                          Transferred(source, {"chapters": [1, 2, 3]}, found))

    data = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_chapters", "-of", "json", task.target],
        check=True, capture_output=True).stdout)
    assert [c["tags"]["title"] for c in data["chapters"]] == ["Part 0", "Part 1", "Part 2"]
    tracks = [s["tags"] for s in data["streams"] if s["codec_type"] == "subtitle"]
    if broken:
        assert not tracks and task.note == "3 chapters"
        return
    assert [(t["language"], t["handler_name"]) for t in tracks] == [("deu", "Name deu"), ("eng", "Name eng")]
    assert not any(s["disposition"]["default"] for s in data["streams"] if s["codec_type"] == "subtitle")
    assert task.note == "3 chapters, 2 subtitles"
    text = subprocess.run(["ffmpeg", "-v", "error", "-i", task.target, "-map", "0:s:1", "-f", "srt", "-"],
                          check=True, capture_output=True).stdout.decode("utf-8")
    assert "Hëllo ö" in text and "00:00:00,500 --> 00:00:01,500" in text
