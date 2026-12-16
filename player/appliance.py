"""Long-running appliance supervisor for unattended playback recovery."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path


LOGGER = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SETTINGS = PROJECT_ROOT / "data" / "settings.json"
RETRY_SECONDS = 3.0


def load_settings(path: Path = DEFAULT_SETTINGS) -> dict:
    try:
        with path.open("r", encoding="utf-8") as settings_file:
            settings = json.load(settings_file)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    return settings if isinstance(settings, dict) else {}


def build_command(settings: dict) -> list[str]:
    python = sys.executable
    media_directory = settings.get("media_directory")
    if not isinstance(media_directory, str) or not media_directory:
        raise ValueError("settings.json must contain media_directory")

    library = settings.get("library")
    state = settings.get("state")
    command = [
        python,
        "-m",
        "player.app",
        "--appliance",
        media_directory,
    ]
    if isinstance(library, str) and library:
        command.extend(["--library", library])
    if isinstance(state, str) and state:
        command.extend(["--state", state])
    return command


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.chdir(PROJECT_ROOT)

    while True:
        try:
            settings = load_settings()
            command = build_command(settings)
            if not Path(settings["media_directory"]).is_dir():
                LOGGER.info("Waiting for media directory")
                time.sleep(RETRY_SECONDS)
                continue

            library_path = Path(settings.get("library", PROJECT_ROOT / "data" / "library.json"))
            if not library_path.is_file():
                LOGGER.info("Waiting for episode library")
                time.sleep(RETRY_SECONDS)
                continue

            process = subprocess.Popen(
                command,
                cwd=PROJECT_ROOT,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=os.environ.copy(),
            )
            process.wait()
            LOGGER.warning("Playback process exited; restarting")
        except (OSError, ValueError) as error:
            LOGGER.warning("Appliance startup problem: %s", error)

        time.sleep(RETRY_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
