"""Application entry point for fullscreen local episode playback."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from player.episodes import load_library
from player.mpv_player import MpvPlayback
from player.state import PlaybackStateStore


LOGGER = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="Play a local episode library in fullscreen MPV.")
    parser.add_argument("media_directory", type=Path, help="directory containing local video files")
    parser.add_argument(
        "--library",
        type=Path,
        default=Path("data/library.json"),
        help="episode library JSON path (default: data/library.json)",
    )
    parser.add_argument(
        "--state",
        type=Path,
        default=Path("data/playback_state.json"),
        help="playback state JSON path (default: data/playback_state.json)",
    )
    parser.add_argument(
        "--mpv",
        type=Path,
        help="MPV executable path (default: find mpv on PATH)",
    )
    parser.add_argument(
        "--pause-display-seconds",
        type=float,
        default=0.0,
        help="turn off the display after this many seconds while paused (default: 0, disabled)",
    )
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    runtime: MpvPlayback | None = None
    try:
        episodes = load_library(arguments.library)
        if not episodes:
            parser.error(f"episode library is empty: {arguments.library}")
        runtime = MpvPlayback(
            episodes=episodes,
            media_directory=arguments.media_directory,
            state_store=PlaybackStateStore(arguments.state),
            mpv_executable=arguments.mpv,
            pause_display_seconds=arguments.pause_display_seconds,
        )
        runtime.start()
        runtime.wait_for_shutdown()
    except KeyboardInterrupt:
        LOGGER.info("Playback interrupted")
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))
    finally:
        if runtime is not None:
            runtime.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
