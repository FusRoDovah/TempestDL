"""Folder pictures, including not touching icons the user has set."""

import io
import os

import pytest
from PIL import Image

from tempestdl.pipeline import folder_cover


def picture(color, size=(640, 360)):
    data = io.BytesIO()
    Image.new("RGB", size, color).save(data, "JPEG")
    return data.getvalue()


def test_icon_is_written_once_and_replaced(tmp_path):
    for color in ("red", "red", "blue"):
        assert folder_cover.set_icon(tmp_path, picture(color))
    icons = list(tmp_path.glob("*.ico"))
    assert len(icons) == 1
    assert icons[0].name in (tmp_path / "desktop.ini").read_text()
    image = Image.open(icons[0])
    assert image.size == (256, 256) and image.convert("RGB").getpixel((9, 9))[2] > 200
    assert os.stat(tmp_path / "desktop.ini").st_file_attributes & 0x6 == 0x6
    (tmp_path / "song.flac").touch()  # the folder stays writable


def test_foreign_icon_is_kept(tmp_path):
    ini = tmp_path / "desktop.ini"
    ini.write_text("[.ShellClassInfo]\nIconResource=mine.ico,0\n")
    assert not folder_cover.set_icon(tmp_path, picture("red"))
    assert "mine.ico" in ini.read_text()


@pytest.mark.parametrize("answer", [None, b"not a picture"])
def test_bad_pictures_are_harmless(tmp_path, monkeypatch, answer):
    monkeypatch.setattr(folder_cover, "fetch_cover", lambda url: answer)
    folder_cover.apply([tmp_path], "u")
    assert not list(tmp_path.iterdir())
