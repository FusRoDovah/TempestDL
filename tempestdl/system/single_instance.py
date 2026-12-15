"""Keeps two copies from working on the same queue file."""

from __future__ import annotations

import ctypes

from tempestdl import APP_NAME

_ALREADY_EXISTS = 183
_RESTORE = 9
_handle = None


def acquire() -> bool:
    """False if another copy runs already; its window is brought to front."""
    global _handle
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _handle = kernel.CreateMutexW(None, False, f"Local\\{APP_NAME}")
    if ctypes.get_last_error() != _ALREADY_EXISTS:
        return True
    user = ctypes.windll.user32
    window = user.FindWindowW(None, APP_NAME)
    if window:
        if user.IsIconic(window):
            user.ShowWindow(window, _RESTORE)
        user.SetForegroundWindow(window)
    return False
