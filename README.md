# TempestDL

Windows app that downloads Spotify playlists, albums and tracks as well as YouTube videos, and
corrects the music metadata with [Beets](https://beets.io).

Spotify only provides the track list. The audio comes from YouTube Music, where the app looks for
exactly the same recording: same title, version, artist and length, official uploads only. Songs
that exist only on the YouTube channel of the artist are found too, if the channel is verified or
links to the same Spotify artist. If there is no exact match, the track is reported as failed instead of downloading something similar.

## Start

- **From source:** double-click `TempestDL.bat`. The first start installs the dependencies.
- **As a program:** double-click `build.bat` once, then start `dist\TempestDL\TempestDL.exe`.
  Keep the whole folder together.

Required: Windows 10/11, [FFmpeg](https://www.gyan.dev/ffmpeg/builds/) and
[Deno](https://deno.com), either on `PATH` or as `ffmpeg.exe`, `ffprobe.exe` and `deno.exe` in a
`bin` folder next to the program. From source also Python 3.11 or newer.

## Good to know

- YouTube streams are lossy (about 130 kbit/s Opus). FLAC avoids a second loss but does not add
  quality; MP3 or AAC files sound practically the same and are much smaller.
- Private Spotify playlists and "Liked Songs" cannot be read. Make the playlist public first.
- Beets changes tags only when MusicBrainz has a confident match. Otherwise the Spotify tags stay.
- Quality and folders apply to links queued afterwards. Rate limit and parallel downloads apply
  immediately.
- Playlist and album folders get their picture as folder icon. Folders that already have their own
  icon are left alone. To add it to older downloads, queue the playlist again: existing files are
  skipped.
- After a restart, unfinished downloads wait as *Paused* and continue where they stopped.
- If YouTube downloads suddenly fail, update: `.venv\Scripts\python -m pip install -U "yt-dlp[default]" spotdl`

Settings, queue, log and the Beets configuration (`beets\config.yaml`) are in `%APPDATA%\TempestDL`.
Partial downloads are in `%LOCALAPPDATA%\TempestDL`.

## Structure

| Folder | Task |
| --- | --- |
| `tempestdl/core` | Queue engine, settings, data models, file planning. Knows nothing about the UI. |
| `tempestdl/sources` | Turns a URL into tracks: `spotify.py`, `youtube.py` |
| `tempestdl/pipeline` | Produces files: matching, download, conversion, tagging, Beets |
| `tempestdl/system` | Windows parts: notifications, sounds, external programs |
| `tempestdl/ui` | Interface (HTML, CSS, JavaScript modules) |
| `tempestdl/bridge.py` | The only connection between UI and engine |

Extending:

- **New source:** implement `Source` (`sources/base.py`) and add it to `SOURCES`.
- **New kind of output:** implement `Handler` (`pipeline/base.py`) and add it to `HANDLERS`.
- **New setting:** add a field to `Settings` and an element with `data-setting="name"` to the page.

## Development

```
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
build.bat                                               # builds dist\TempestDL
cd tools\ui && npm install && npm run build              # only after changing CSS classes
```
