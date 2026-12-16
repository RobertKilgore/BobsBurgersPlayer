# Bob's Burgers Player

The project provides a local episode library scanner, episode selection, and fullscreen MPV playback. It is controlled with keyboard shortcuts for development; physical buttons and notifications are not implemented yet. Python code uses only the standard library.

## Scan a media directory

From the project directory, run:

```powershell
python -m player.main "D:\Media\Bobs Burgers"
```

The command writes `data/library.json` by default. Choose another output path with `--output`:

```powershell
python -m player.main "D:\Media\Bobs Burgers" --output "D:\Media\library.json"
```

The scanner recognizes names such as `S01E02`, `1x02`, and `Season 1 Episode 2`, and can infer a season from a `Season 01` or `S01` folder. Supported video extensions include MP4, MKV, AVI, MOV, WebM, and WMV. Unnumbered videos are retained after numbered episodes and sorted by title.

Library paths are relative to the scanned media directory and use forward slashes. The JSON episode objects contain `path`, `title`, `season`, and `episode`; titles and numbering may be edited directly in the JSON file. Rescanning regenerates the library from filenames.

## Episode titles

`data/episode_titles.json` is the offline lookup table for numbered episodes. It was generated from TVmaze's Bob's Burgers episode metadata and maps season/episode numbers to canonical titles. On scanning, this table takes precedence over text in the filename; unmatched specials fall back to their filename-derived title. Display labels use the form `S01E01: Human Flesh`.

To refresh the bundled table when new episodes are available, run `python tools/generate_episode_titles.py` while online, then rescan the media folder. Playback itself uses only the local JSON file and works offline.

## Playback

Install the MPV player executable on the system. On Debian, install it with `sudo apt install mpv`. On Windows, install an MPV build and ensure its executable is available on `PATH`, or pass the path with `--mpv`. Playback communicates with the local MPV process over JSON IPC, so a separate libmpv DLL and Python binding are not required.

Generate the library first, then launch playback from the project directory:

```powershell
python -m player.main "D:\Media\Bobs Burgers"
python -m player.app "D:\Media\Bobs Burgers"
```

The playback command reads `data/library.json` and resumes from `data/playback_state.json`. Use `--library`, `--state`, and `--mpv` to select different JSON files or the MPV executable.

Keyboard controls: Space pauses/resumes, Right advances, Left returns to the previous selection (or restarts the current episode if more than five seconds have played), Home selects the first chronological episode, `s` toggles shuffle, and `+`/`-` adjust volume. Debug controls: `f` seeks forward 30 seconds; `x` toggles between normal speed and 10x. Episode starts and shuffle changes appear briefly in a centered, styled MPV OSD banner; the full-screen player controller remains hidden.

`PlaybackController` in `player.playback` owns chronology, shuffle and navigation history. `MpvPlayback` in `player.mpv_player` handles MPV events and transport, while `player.state` saves resume position and navigation state atomically. Shuffle does not repeat an episode until its current shuffled bag is exhausted.

## Editing kill switch

Press `q` or `Escape` during playback to stop MPV cleanly and enter editing mode. The app writes `data/editing_mode.marker`; the appliance supervisor detects this marker and stays idle instead of restarting playback.

### Windows

Stop MPV and then remove the marker with:

```powershell
Remove-Item -Force "data\editing_mode.marker" -ErrorAction SilentlyContinue
```

Restart playback with:

```powershell
python -m player.app "D:\Media\Bobs Burgers"
```

### Debian appliance

Stop the supervisor, remove the marker, and resume:

```bash
sudo systemctl stop bobs-burgers.service
rm -f /opt/bobs-burgers/data/editing_mode.marker
sudo systemctl start bobs-burgers.service
```

## Tests

```powershell
python -m unittest discover -s tests -v
```