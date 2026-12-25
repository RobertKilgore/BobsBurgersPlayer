# Bob's Burgers Player

The project provides a local episode library scanner, episode selection, and fullscreen MPV playback. It is controlled with keyboard shortcuts, and an optional Raspberry Pi Pico 2 can provide physical buttons as a USB keyboard. Python code uses only the standard library.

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

The playback command reads `data/library.json` and resumes the episode, position, and MPV volume saved in `data/playback_state.json`. Use `--library`, `--state`, and `--mpv` to select different JSON files or the MPV executable.

Keyboard controls: Space pauses/resumes, Right advances, Left returns to the previous selection (or restarts the current episode if more than five seconds have played), Home selects the first chronological episode, `s` toggles shuffle, and `+`/`-` adjust volume. Debug controls: `f` seeks forward 30 seconds; `x` toggles between normal speed and 10x. Episode starts and shuffle changes appear briefly in a centered, styled MPV OSD banner; the full-screen player controller remains hidden.

Automatic display sleep is disabled during playback. When paused, the display can turn off after the configured pause timeout and wakes when playback resumes.

`PlaybackController` in `player.playback` owns chronology, shuffle and navigation history. `MpvPlayback` in `player.mpv_player` handles MPV events and transport, while `player.state` saves resume position and navigation state atomically. Shuffle does not repeat an episode until its current shuffled bag is exhausted.

### Optional Pico 2 button controller

The Pico presents as a standard USB keyboard and uses the same playback shortcuts. Follow [the Pico 2 controller setup](tools/pico2_controller/README.md) to install its CircuitPython firmware and wire buttons. The Chromebook needs no additional package or player configuration; once the Pico is set up, plug it into USB while the player is running.

## Editing kill switch

Press `q`, `Escape`, or `Ctrl+Alt+R` during playback to stop MPV cleanly and enter editing/recovery mode. The app writes `data/editing_mode.marker`; the appliance supervisor detects this marker and stays idle instead of restarting playback.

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

Press `Ctrl+Alt+R`, `q`, or `Escape` during playback to stop MPV and enter recovery mode. This writes `data/editing_mode.marker` and triggers the full desktop recovery script. It removes the appliance kiosk configuration, stops `bobs-burgers.service`, restores LightDM and graphical boot, and permits immediate desktop use.

The marker itself also prevents the appliance supervisor from restarting MPV while recovery mode is active.

To leave recovery mode and restart the kiosk immediately without rebooting:

```bash
sudo /usr/local/sbin/bobs-burgers-restart-kiosk
```

This removes `data/editing_mode.marker`, reinstalls the kiosk LightDM and GRUB settings, enables the appliance service, and restarts LightDM.

If the kiosk has been recovered and `/usr/local/sbin/bobs-burgers-restart-kiosk` is not installed, update and reinstall the deployment:

```bash
sudo -u bobs git -C /opt/bobs-burgers pull origin main
chmod +x /opt/bobs-burgers/deploy/*.sh
sudo /opt/bobs-burgers/deploy/install_appliance.sh
sudo /usr/local/sbin/bobs-burgers-restart-kiosk
```

If the `/opt/bobs-burgers` clone reports deleted files or Git does not recognize it because it is owned by `bobs`, restore tracked files before making any commit:

```bash
sudo -u bobs git -C /opt/bobs-burgers fetch origin
sudo -u bobs git -C /opt/bobs-burgers reset --hard origin/main
sudo -u bobs git -C /opt/bobs-burgers clean -fd
sudo -u bobs git -C /opt/bobs-burgers status
```

This is destructive to uncommitted or untracked files in `/opt/bobs-burgers`. Back up local media configuration first when needed, especially `data/` files:

```bash
sudo cp -a /opt/bobs-burgers/data /opt/bobs-burgers-data-backup
```

## Tests

```powershell
python -m unittest discover -s tests -v
```