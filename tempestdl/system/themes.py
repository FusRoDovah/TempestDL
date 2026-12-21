"""Tempest themes: the shared look of all Tempest apps, from the tempest-themes package.

TempestDL never needs TempestHome for this. The themes come with the program, the shared folder
(%APPDATA%\\Tempest) is created by whichever Tempest app starts first, and if it is broken the
built-in themes are used. DL only changes its own entry in the shared settings.
"""

from __future__ import annotations

import logging
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)
APP_ID = "tempestdl"
PARTS = ("web", "fonts", "motifs")  # what the page loads: the adapter, its data, the fonts, the art animations


def prepare_page_files(ui: Path) -> None:
    """Put the theme files next to the page (ui/tt), where the window can load them.

    The built program has them from the build. From source they are copied from the installed
    package, again whenever its version changes.
    """
    if getattr(sys, "frozen", False):
        return
    from tempest_themes import __version__, data_dir

    target = ui / "tt"
    stamp = target / "version.txt"
    if (stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == __version__
            and all((target / part).is_dir() for part in PARTS)):
        return
    shutil.rmtree(target, ignore_errors=True)
    for part in PARTS:
        shutil.copytree(data_dir() / part, target / part)
    stamp.write_text(__version__, encoding="utf-8")


class Themes:
    def __init__(self, root: Path | None = None) -> None:
        from tempest_themes import ThemeStore

        self.store = ThemeStore(APP_ID, root)
        self._watcher: Any = None
        try:
            self.store.ensure()
        except OSError:
            log.warning("The shared theme folder could not be prepared; the built-in themes are used", exc_info=True)

    def current(self) -> dict[str, Any]:
        """The theme DL shows now, with its background art (None if it has none)."""
        r = self.store.resolve()
        return {"theme": r.theme.data, "motif": r.motif_svg, "source": r.source, "reason": r.reason}

    def overview(self) -> dict[str, Any]:
        """The themes to choose from and DL's own choice (None: it follows the global theme)."""
        config = self.store.read_config()
        entry = config["apps"].get(APP_ID, {})
        themes = [{"id": t.id, "name": t.data["name"]} for t in self.store.list_themes()]
        themes.sort(key=lambda t: (t["id"] != "default", t["name"].lower()))
        names = {t["id"]: t["name"] for t in themes}
        own = entry.get("theme") if entry.get("override") or config["mode"] == "individual" else None
        return {"themes": themes, "own": own, "mode": config["mode"], "global": config["global"],
                "globalName": names.get(config["global"], config["global"])}

    def choose(self, theme: str | None) -> dict[str, Any]:
        if theme is not None and theme not in {t.id for t in self.store.list_themes()}:
            raise ValueError("This theme is not installed")
        try:
            self.store.set_app_theme(theme, override=theme is not None)
        except OSError as problem:
            raise ValueError("The shared theme settings could not be saved") from problem
        return self.overview()

    def watch(self, changed: Callable[[], None]) -> None:
        from tempest_themes import ConfigWatcher

        self._watcher = ConfigWatcher(self.store, lambda _resolved: changed())
        self._watcher.start()

    def close(self) -> None:
        if self._watcher:
            self._watcher.stop()
