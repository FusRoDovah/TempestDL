"""Starts TempestDL: builds the parts, connects them and opens the window."""

from __future__ import annotations

import ctypes
import logging
import mimetypes
import sys
from logging.handlers import RotatingFileHandler

from tempestdl import APP_NAME
from tempestdl.core import paths

log = logging.getLogger("tempestdl")


def _setup_logging() -> None:
    folder = paths.config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "tempestdl.log", maxBytes=1_000_000, backupCount=2,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler])
    log.setLevel(logging.INFO)


def main() -> None:
    from tempestdl.system import single_instance
    if not single_instance.acquire():
        return
    _setup_logging()
    # Windowed programs have no console, but some libraries print anyway.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open("NUL", "w", encoding="utf-8"))
    # The registry of some Windows systems maps .js to text/plain, which
    # browsers refuse for modules.
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("font/woff2", ".woff2")
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)

    import webview

    from tempestdl.bridge import Bridge
    from tempestdl.core.engine import Engine
    from tempestdl.core.settings import SettingsStore
    from tempestdl.system.notifications import Tray
    from tempestdl.system.themes import prepare_page_files

    settings = SettingsStore(paths.config_dir() / "settings.json")
    tray = Tray()
    engine = Engine(settings, paths.config_dir() / "queue.json", paths.temp_dir(),
                    on_settled=lambda job: bridge._job_settled(job),
                    on_blocked=lambda: bridge._youtube_blocked())
    try:
        prepare_page_files(paths.resource("ui"))
    except OSError:
        log.warning("The theme files could not be copied next to the page", exc_info=True)
    bridge = Bridge(engine, settings, tray)
    window = webview.create_window(
        APP_NAME, str(paths.resource("ui", "index.html")), js_api=bridge,
        width=1440, height=960, min_size=(1060, 680), background_color="#080F11",
    )
    bridge._attach(window)
    window.events.shown += lambda: tray.attach(window.native)
    window.events.closed += tray.close
    log.info("Started")
    webview.start(icon=str(paths.resource("ui", "icon.ico")), private_mode=True)
    bridge._close()
    engine.shutdown()
    log.info("Closed")
