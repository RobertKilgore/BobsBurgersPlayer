"""Autonomous appliance supervisor with silent startup and infinite recovery."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path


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


def main() -> int:
    logging.basicConfig(level=logging.CRITICAL)
    os.chdir(PROJECT_ROOT)

    while True:
        if editing_mode_active():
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

        if media_path.is_dir() and library_path.is_file():
            try:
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
                    ],
                    cwd=PROJECT_ROOT,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=os.environ.copy(),
                )
                process.wait()
            except OSError:
                pass

        time.sleep(RETRY_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
