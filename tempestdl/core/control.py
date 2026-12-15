"""Cooperative pause/cancel and the bandwidth limit shared by all streams."""

from __future__ import annotations

import threading
import time
from collections import deque

from yt_dlp.utils import DownloadCancelled


# yt-dlp lets DownloadCancelled escape from its hooks untouched, so both
# signals derive from it.
class Paused(DownloadCancelled):
    msg = "Paused"


class Cancelled(DownloadCancelled):
    msg = "Cancelled"


class Control:
    """Signals one running task. Long operations call check() regularly."""

    def __init__(self) -> None:
        self._signal: type[DownloadCancelled] | None = None
        self._event = threading.Event()

    def pause(self) -> None:
        if self._signal is None:
            self._signal = Paused
            self._event.set()

    def cancel(self) -> None:
        self._signal = Cancelled
        self._event.set()

    def check(self) -> None:
        if self._signal is not None:
            raise self._signal()

    def sleep(self, seconds: float) -> None:
        self._event.wait(seconds)
        self.check()


class RateLimiter:
    """Token bucket: the configured rate is the total over all streams."""

    def __init__(self, bytes_per_second: float) -> None:
        self._lock = threading.Lock()
        self._rate = max(1.0, bytes_per_second)
        self._free_at = 0.0

    def set_rate(self, bytes_per_second: float) -> None:
        with self._lock:
            now = time.monotonic()
            debt = max(0.0, self._free_at - now) * self._rate
            self._rate = max(1.0, bytes_per_second)
            self._free_at = now + debt / self._rate

    def consume(self, count: int, control: Control) -> None:
        """Account for `count` received bytes and wait until they are paid for."""
        if count <= 0:
            return
        with self._lock:
            self._free_at = max(self._free_at, time.monotonic()) + count / self._rate
            target = self._free_at
        while True:
            control.check()
            with self._lock:
                # A raised limit shortens the wait of streams already sleeping.
                target = min(target, self._free_at)
            remaining = target - time.monotonic()
            if remaining <= 0:
                return
            control.sleep(min(remaining, 0.25))


class Pacer:
    """Spreads requests: `burst` of them at once, after that one every `gap` seconds."""

    def __init__(self, burst: int, gap: float) -> None:
        self._lock = threading.Lock()
        self._gap, self._credit = gap, burst * gap
        self._next = 0.0  # when the next request would be due without any credit

    def count(self) -> float:
        """Register one request and return the time at which it may start."""
        with self._lock:
            self._next = max(self._next, time.monotonic()) + self._gap
            return self._next - self._credit

    def wait(self, control: Control) -> None:
        start = self.count()
        try:
            while (remaining := start - time.monotonic()) > 0:
                control.sleep(remaining)
        except DownloadCancelled:
            with self._lock:
                self._next -= self._gap  # it was never sent
            raise


class SpeedMeter:
    """Transfer rate over the last few seconds; falls to zero on a stall."""

    WINDOW = 4.0

    def __init__(self) -> None:
        self._samples: deque[tuple[float, int]] = deque()
        self._lock = threading.Lock()

    def add(self, count: int) -> None:
        with self._lock:
            self._samples.append((time.monotonic(), count))
            self._trim()

    def rate(self) -> float:
        with self._lock:
            self._trim()
            if not self._samples:
                return 0.0
            span = max(1.0, time.monotonic() - self._samples[0][0])
            return sum(count for _, count in self._samples) / span

    def reset(self) -> None:
        with self._lock:
            self._samples.clear()

    def _trim(self) -> None:
        limit = time.monotonic() - self.WINDOW
        while self._samples and self._samples[0][0] < limit:
            self._samples.popleft()
