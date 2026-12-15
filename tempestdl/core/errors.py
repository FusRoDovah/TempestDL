"""Exceptions and the translation of raw failures into readable ones."""

from __future__ import annotations

import errno
import re

NETWORK = "network"
BLOCKED = "blocked"  # YouTube refuses this connection for a while
GENERIC = "generic"

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_YTDLP_PREFIX = re.compile(r"^(ERROR:\s*)?(\[[\w:+-]+\]\s*)?([\w-]{6,}:\s+)?")
_NETWORK_HINTS = (
    "timed out", "timeout", "getaddrinfo", "connection", "network is unreachable",
    "temporary failure in name resolution", "remote end closed", "max retries exceeded",
    "failed to resolve", "incompleteread", "winerror 10",
)
_TRANSIENT_HINTS = ("http error 403", "http error 5")
_BLOCKED_HINTS = ("not a bot", "http error 429", "http 429", "too many requests",
                  "rate-limited by youtube")


class DownloadFailure(Exception):
    """A failure with a message that can be shown to the user as it is."""

    def __init__(self, message: str, kind: str = GENERIC, retryable: bool = False):
        super().__init__(message)
        self.kind = kind
        self.retryable = retryable


def describe(exc: BaseException) -> DownloadFailure:
    """Turn any exception into a DownloadFailure."""
    if isinstance(exc, DownloadFailure):
        return exc
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return DownloadFailure("The target disk is full")
    if isinstance(exc, PermissionError):
        return DownloadFailure(f"No permission to write {exc.filename or 'the target folder'}")

    text = _ANSI.sub("", str(exc)).strip() or type(exc).__name__
    low = text.lower()
    if any(hint in low for hint in _BLOCKED_HINTS):
        return DownloadFailure("YouTube is limiting this connection", BLOCKED)
    if any(hint in low for hint in _NETWORK_HINTS):
        return DownloadFailure("Connection lost", NETWORK, retryable=True)
    text = _YTDLP_PREFIX.sub("", text.splitlines()[0], count=1)
    if len(text) > 180:
        text = text[:177] + "..."
    return DownloadFailure(text, retryable=any(hint in low for hint in _TRANSIENT_HINTS))
