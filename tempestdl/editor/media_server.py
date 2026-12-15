"""Lets the page play one local file.

The file is only reachable from this computer and only with a random address.
"""

from __future__ import annotations

import mimetypes
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_BLOCK = 256 * 1024
_TYPES = {".flac": "audio/flac", ".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".opus": "audio/ogg",
          ".ogg": "audio/ogg", ".wav": "audio/wav", ".mp4": "video/mp4", ".webm": "video/webm",
          ".mkv": "video/x-matroska", ".mov": "video/mp4"}


def byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """First and last byte of a Range header. ValueError if it cannot be served."""
    found = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not found or not any(found.groups()):
        return None
    first, last = found.groups()
    if not first:
        start, end = max(0, size - int(last)), size - 1
    else:
        start, end = int(first), min(int(last or size - 1), size - 1)
    if start > end:
        raise ValueError("outside of the file")
    return start, end


class MediaServer:
    def __init__(self) -> None:
        self._files: dict[str, Path] = {}
        self._server: ThreadingHTTPServer | None = None

    def share(self, file: Path) -> str:
        """Make `file` the only reachable one and return its address."""
        if self._server is None:
            files = self._files

            class Handler(_Handler):
                shared = files

            self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            self._server.daemon_threads = True
            threading.Thread(target=self._server.serve_forever, name="media", daemon=True).start()
        key = secrets.token_urlsafe(24)
        self._files.clear()
        self._files[f"/{key}"] = file
        return f"http://127.0.0.1:{self._server.server_port}/{key}"

    def clear(self) -> None:
        self._files.clear()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60
    shared: dict[str, Path] = {}

    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        file = self.shared.get(self.path)
        try:
            stream = file.open("rb") if file else None
        except OSError:
            stream = None
        if not file or not stream:
            self._head(404, 0)
            return
        with stream:
            size = stream.seek(0, 2)
            try:
                wanted = byte_range(self.headers.get("Range"), size)
            except ValueError:
                self._head(416, 0, {"Content-Range": f"bytes */{size}"})
                return
            start, end = wanted or (0, size - 1)
            kind = _TYPES.get(file.suffix.lower()) or mimetypes.guess_type(file.name)[0]
            headers = {"Content-Type": kind or "application/octet-stream",
                       "Accept-Ranges": "bytes", "Cache-Control": "no-store"}
            if wanted:
                headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            left = end - start + 1
            stream.seek(start)
            try:
                self._head(206 if wanted else 200, left, headers)
                while left > 0 and (block := stream.read(min(_BLOCK, left))):
                    self.wfile.write(block)
                    left -= len(block)
            except OSError:  # the player jumped elsewhere and closed the connection
                self.close_connection = True

    def _head(self, status: int, length: int, headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(length))
        self.end_headers()
