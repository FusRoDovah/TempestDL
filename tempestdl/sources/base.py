"""Contract for everything that can turn a URL into tracks.

To support another service, implement Source and add it to SOURCES in
`tempestdl/sources/__init__.py`.
"""

from __future__ import annotations

from typing import Protocol

from tempestdl.core.models import Collection, Track


class Source(Protocol):
    name: str

    def matches(self, url: str) -> bool:
        """Whether this source is responsible for `url`."""

    def resolve(self, url: str) -> Collection:
        """List the tracks behind `url`."""

    def complete(self, track: Track) -> Track:
        """Fill in details that resolve() leaves out. Called once per track."""
