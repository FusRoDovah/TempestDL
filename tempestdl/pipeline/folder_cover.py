"""Shows the playlist or album picture as the icon of its folder in Explorer.

Windows reads the icon from a hidden `desktop.ini` inside the folder. The path
in it is relative, so the picture survives moving or copying the folder.
"""

from __future__ import annotations

import ctypes
import hashlib
import io
import logging
from pathlib import Path

from tempestdl.pipeline.tagging import fetch_cover

log = logging.getLogger(__name__)

_PREFIX = "folder-cover-"
_SIZES = [(size, size) for size in (16, 32, 48, 64, 128, 256)]
_READONLY, _HIDDEN, _SYSTEM, _NORMAL = 0x1, 0x2, 0x4, 0x80
_UPDATE_ITEM, _PATH = 0x2000, 0x5


def apply(folders: list[Path], cover_url: str) -> None:
    """Give all `folders` the picture. Problems are logged, never raised."""
    picture = fetch_cover(cover_url)
    if not picture:
        return
    for folder in folders:
        try:
            set_icon(folder, picture)
        except Exception:
            log.exception("No folder picture for %s", folder)


def set_icon(folder: Path, picture: bytes) -> bool:
    """Returns False if the folder has an icon set by somebody else."""
    # A new name per picture, because Explorer caches icons by file name.
    icon = folder / f"{_PREFIX}{hashlib.sha1(picture).hexdigest()[:10]}.ico"
    ini = folder / "desktop.ini"
    if ini.exists():
        if _PREFIX not in ini.read_bytes().decode("utf-8", "replace"):
            return False
        if icon.exists():
            return True
        _attributes(ini, _NORMAL)  # hidden files cannot be overwritten
    for old in folder.glob(f"{_PREFIX}*.ico"):
        _attributes(old, _NORMAL)
        old.unlink()
    icon.write_bytes(_to_icon(picture))
    ini.write_text(f"[.ShellClassInfo]\nIconResource={icon.name},0\nConfirmFileOp=0\n",
                   encoding="ascii")
    _attributes(icon, _HIDDEN)
    _attributes(ini, _HIDDEN | _SYSTEM)
    _attributes(folder, _READONLY)  # only tells Explorer to read desktop.ini
    ctypes.windll.shell32.SHChangeNotify(_UPDATE_ITEM, _PATH, ctypes.c_wchar_p(str(folder)), None)
    return True


def _to_icon(picture: bytes) -> bytes:
    from PIL import Image, ImageOps
    image = ImageOps.fit(Image.open(io.BytesIO(picture)).convert("RGBA"), (256, 256),
                         Image.Resampling.LANCZOS)
    output = io.BytesIO()
    image.save(output, "ICO", sizes=_SIZES)
    return output.getvalue()


def _attributes(path: Path, value: int) -> None:
    if not ctypes.windll.kernel32.SetFileAttributesW(str(path), value):
        raise ctypes.WinError()
