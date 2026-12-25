"""Autonomous appliance supervisor with silent startup and infinite recovery."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from player.episodes import refresh_library_if_changed


LOGGER = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SETTINGS_PATH = PROJECT_ROOT / "data" / "appliance_settings.json"
EDITING_MARKER = PROJECT_ROOT / "data" / "editing_mode.marker"
RETRY_SECONDS = 3.0


def read_settings() -> dict:
    try:
        settings = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        return settings if isinstance(settings, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def editing_mode_active(marker_path: Path = EDITING_MARKER) -> bool:
    return marker_path.is_file()


def start_full_desktop_recovery() -> bool:
    """Invoke the installed recovery script so marker mode restores the normal desktop."""

    script = Path("/usr/local/sbin/bobs-burgers-recover")
    sudo = shutil.which("sudo")
    if not script.is_file() or not sudo:
        return False

    try:
        subprocess.Popen(
            [sudo, "-n", str(script)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError:
        return False


def get_pause_display_seconds() -> str:
    value = os.environ.get("PAUSE_DISPLAY_SECONDS", "60")
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = 60.0
    return str(max(0.0, seconds))


def keep_kiosk_session_active() -> None:
    sudo = shutil.which("sudo")
    script = Path("/usr/local/sbin/bobs-burgers-wake-kiosk")
    if not sudo or not script.is_file():
        return
    try:
        subprocess.run(
            [sudo, "-n", str(script)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=4.0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    os.chdir(PROJECT_ROOT)

    recovery_started = False

    while True:
        if editing_mode_active():
            if not recovery_started:
                recovery_started = start_full_desktop_recovery()
            time.sleep(RETRY_SECONDS)
            continue

        settings = read_settings()
        media_directory = settings.get("media_directory")
        library = settings.get("library")
        state = settings.get("state")

        if isinstance(media_directory, str) and media_directory:
            media_path = Path(media_directory)
        else:
            media_path = Path("/media/bobs-burgers")

        if isinstance(library, str) and library:
            library_path = Path(library)
        else:
            library_path = PROJECT_ROOT / "data" / "library.json"

        if isinstance(state, str) and state:
            state_path = Path(state)
        else:
            state_path = PROJECT_ROOT / "data" / "playback_state.json"

        if media_path.is_dir():
            try:
                refresh_library_if_changed(media_path, library_path)
                process = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "player.app",
                        str(media_path),
                        "--library",
                        str(library_path),
                        "--state",
                        str(state_path),
                        "--mpv",
                        "/usr/bin/mpv",
                        "--pause-display-seconds",
                        get_pause_display_seconds(),
                    ],
                    cwd=PROJECT_ROOT,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    env=os.environ.copy(),
                )
                process.wait()
            except (OSError, ValueError) as error:
                LOGGER.warning("Could not start playback: %s", error)

        keep_kiosk_session_active()
        time.sleep(RETRY_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
