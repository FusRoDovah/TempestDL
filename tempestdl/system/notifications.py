"""Sounds and Windows notifications."""

from __future__ import annotations

import ctypes
import logging
import winsound
from typing import Any

from tempestdl import APP_NAME
from tempestdl.core.paths import resource

log = logging.getLogger(__name__)

SOUND_FILES = {
    "Rimuru Chime": "rimuru_chime.wav",
    "Great Sage Ping": "great_sage_ping.wav",
    "Magicule Pulse": "magicule_pulse.wav",
}


def play(sound: str) -> None:
    if name := SOUND_FILES.get(sound):
        flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
        try:
            winsound.PlaySound(str(resource("ui", "sounds", name)), flags)
        except RuntimeError:
            log.warning("Sound could not be played")


class Tray:
    """Shows a Windows notification while the window is in the background."""

    def __init__(self) -> None:
        self._form: Any = None
        self._icon: Any = None

    def attach(self, form: Any) -> None:
        self._form = form

    def notify(self, message: str) -> None:
        form = self._form
        if form is None:
            return
        try:
            from System import Action  # provided by pythonnet
            form.BeginInvoke(Action(lambda: self._show(message)))
        except Exception:
            log.exception("Windows notification failed")

    def _show(self, message: str) -> None:
        if ctypes.windll.user32.GetForegroundWindow() == self._form.Handle.ToInt64():
            return  # the in-app toast is visible
        from System.Drawing import Icon
        from System.Windows.Forms import NotifyIcon, ToolTipIcon
        if self._icon is None:
            self._icon = NotifyIcon()
            self._icon.Icon = Icon(str(resource("ui", "icon.ico")))
            self._icon.Text = APP_NAME
            self._icon.BalloonTipClosed += lambda *_: self._hide()
            self._icon.BalloonTipClicked += lambda *_: self._open()
        self._icon.Visible = True
        self._icon.ShowBalloonTip(5000, APP_NAME, message, getattr(ToolTipIcon, "None"))

    def _hide(self) -> None:
        self._icon.Visible = False

    def _open(self) -> None:
        from System.Windows.Forms import FormWindowState
        if self._form.WindowState == FormWindowState.Minimized:
            self._form.WindowState = FormWindowState.Normal
        self._form.Activate()
        self._hide()

    def close(self) -> None:
        if self._icon is not None:
            self._icon.Dispose()
