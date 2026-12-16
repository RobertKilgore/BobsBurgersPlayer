"""Command-line entry point for scanning a local episode library."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from player.episodes import scan_directory, save_library


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan local videos into an episode library.")
    parser.add_argument("media_directory", type=Path, help="directory containing local video files")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/library.json"),
        help="library JSON output path (default: data/library.json)",
    )
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

    try:
        episodes = scan_directory(arguments.media_directory)
        save_library(episodes, arguments.output)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(f"Saved {len(episodes)} episode(s) to {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
