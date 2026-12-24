# TempestDL

Windows app that downloads Spotify playlists, albums and tracks as well as YouTube videos, and
corrects the music metadata with [Beets](https://beets.io).

Spotify only provides the track list. The audio comes from YouTube Music, where the app looks for
exactly the same recording: same title, version, artist and length, official uploads only. Songs
that exist only on the YouTube channel of the artist are found too, if the channel is verified or
links to the same Spotify artist. If there is no exact match, the track is reported as failed instead of downloading something similar.

## Start

- **Finished program:** download the ZIP from the *Releases* page on GitHub, unpack it and start
  `TempestDL.exe`.
- **From source:** double-click `TempestDL.bat`. The first start installs the dependencies.
- **Build it yourself:** double-click `build.bat` once, then start `dist\TempestDL\TempestDL.exe`.
  Keep the whole folder together.

Required: Windows 10/11. From source also Python 3.11 or newer.
[FFmpeg](https://www.gyan.dev/ffmpeg/builds/) and [Deno](https://deno.com) are included in the
finished program. `build.bat` and `TempestDL.bat` download them into `bin` the first time.

## Many playlists at once

Paste the link to a Spotify profile (in Spotify: profile → ⋯ → Share → Copy link to profile) and
tick the playlists to download. No login is needed, but only public playlists that are shown on
the profile can be listed. Liked Songs cannot be read; copy them into a playlist first.

## Cutting files

The scissors on a finished download, or **Cut a File** for any other audio or video file, open the
cut panel. Drag over the timeline to mark as many segments as you like, choose whether to remove
them or keep only them, listen to the result and save it as one file or as separate files. New
files are written next to the original, which is never changed.

| Key | |
| --- | --- |
| Space / P | Play the original / the result |
| I / O | Start / end a segment at the play position |
| ← → | Jump 2 seconds, with Shift 0.1 seconds |
| Delete | Delete the selected segment |
| Ctrl + mouse wheel | Zoom |

MP3 and AAC are cut without encoding again, accurate to about 0.03 seconds. FLAC and WAV are cut
exactly and without loss. Videos are encoded again, because only that allows exact cuts.

## Good to know

- YouTube streams are lossy (about 130 kbit/s Opus). FLAC avoids a second loss but does not add
  quality; MP3 or AAC files sound practically the same and are much smaller.
- Private Spotify playlists and "Liked Songs" cannot be read. Make the playlist public first.
- Videos contain their chapter markers and all subtitles provided by the creator. Automatic captions
  are left out. Cutting a video removes both, because their times would no longer fit.
- Beets changes tags only when MusicBrainz has a confident match. Otherwise the Spotify tags stay.
- Quality and folders apply to links queued afterwards. Rate limit and parallel downloads apply
  immediately.
- Playlist and album folders get their picture as folder icon. Folders that already have their own
  icon are left alone. To add it to older downloads, queue the playlist again: existing files are
  skipped.
- YouTube blocks connections that download more than about 300 songs per hour. Long playlists are
  therefore slowed down to about 260 per hour after the first 40 songs. If YouTube blocks anyway,
  the queue pauses by itself: wait a few hours, then resume.
- After a restart, unfinished downloads wait as *Paused* and continue where they stopped.
- For TempestHome, DL keeps `%APPDATA%\Tempest\activity\tempestdl.json` up to date with your recent
  downloads and how far they are, which Home shows on its dashboard. The file stays on this computer;
  *Share with TempestHome* in the settings switches it off and removes it. DL works the same without
  TempestHome.
- With *Look: Tempest theme*, DL takes the theme's colors, fonts, corner roundness and border width.
  A theme that has animated background art shows it in place of the
  slimes, and translucent theme colors let it shine through the panels. *Theme background art* in
  the settings switches it off; with Windows' animation effects off it stands still.
- If YouTube downloads suddenly fail, update: `.venv\Scripts\python -m pip install -U "yt-dlp[default]" spotdl`

Settings, queue, log and the Beets configuration (`beets\config.yaml`) are in `%APPDATA%\TempestDL`.
Partial downloads are in `%LOCALAPPDATA%\TempestDL`.

## Structure

| Folder | Task |
| --- | --- |
| `tempestdl/core` | Queue engine, settings, data models, file planning. Knows nothing about the UI. |
| `tempestdl/sources` | Turns a URL into tracks: `spotify.py`, `youtube.py` |
| `tempestdl/pipeline` | Produces files: matching, download, conversion, tagging, Beets, cutting |
| `tempestdl/editor` | Serves the cut panel: preview and waveform of one local file |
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
node --test tests/segments.test.mjs
build.bat                                               # builds dist\TempestDL
cd tools\ui && npm install && npm run build              # only after changing CSS classes
```

### New release

1. If there are newer versions of Deno and FFmpeg, enter them with their checksums in
   `tools/fetch_tools.py`. YouTube sometimes needs a current Deno.
2. Raise `__version__` in `tempestdl/__init__.py` and merge it into `main`.
3. Push a tag with the same number: `git tag v1.1.0` and `git push origin v1.1.0`.

GitHub then builds the program, runs the tests and publishes the ZIP
(`.github/workflows/release.yml`).
