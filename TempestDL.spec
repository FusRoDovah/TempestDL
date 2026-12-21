# Build with: build.bat
from PyInstaller.utils.hooks import collect_all, collect_submodules, copy_metadata

from tempest_themes import data_dir

datas = [("tempestdl/ui", "tempestdl/ui")]
# The Tempest themes: the page loads the adapter, the fonts and the art animations from ui/tt.
datas += [(str(data_dir() / part), f"tempestdl/ui/tt/{part}") for part in ("web", "fonts", "motifs")]
binaries = []
hiddenimports = collect_submodules("tempestdl")

# These packages load modules or data files by name at runtime.
for package in ("beets", "beetsplug", "pykakasi", "spotdl", "SpotipyFree",
                "spotapi", "ytmusicapi", "yt_dlp", "yt_dlp_ejs", "mediafile", "tempest_themes"):
    found = collect_all(package)
    datas += found[0]
    binaries += found[1]
    hiddenimports += found[2]
for package in ("beets", "ytmusicapi", "spotdl"):
    datas += copy_metadata(package)

a = Analysis(["tempestdl/__main__.py"], pathex=["."], datas=datas, binaries=binaries,
             hiddenimports=hiddenimports, excludes=["pytest", "tkinter"])
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="TempestDL", console=False,
          icon="tempestdl/ui/icon.ico")
COLLECT(exe, a.binaries, a.datas, name="TempestDL")
