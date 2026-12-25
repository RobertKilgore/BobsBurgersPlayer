"""Episode metadata, filename parsing, scanning, and JSON library storage."""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping


LOGGER = logging.getLogger(__name__)
LIBRARY_VERSION = 1
TITLE_LOOKUP_VERSION = 1
DEFAULT_TITLE_LOOKUP_PATH = Path(__file__).resolve().parents[1] / "data" / "episode_titles.json"
VIDEO_EXTENSIONS = frozenset(
    {".avi", ".m4v", ".mkv", ".mov", ".mp4", ".mpeg", ".mpg", ".ogv", ".webm", ".wmv"}
)

_EPISODE_PATTERNS = (
    re.compile(r"\bS(?P<season>\d{1,2})[\s._-]*E(?P<episode>\d{1,3})\b", re.IGNORECASE),
    re.compile(r"\b(?P<season>\d{1,2})\s*x\s*(?P<episode>\d{1,3})\b", re.IGNORECASE),
    re.compile(
        r"\bSeason[\s._-]*(?P<season>\d{1,2})[\s._-]*Episode[\s._-]*(?P<episode>\d{1,3})\b",
        re.IGNORECASE,
    ),
)
_SEASON_DIRECTORY_PATTERN = re.compile(r"^(?:season[\s._-]*|s)(\d{1,2})$", re.IGNORECASE)


class LibraryError(ValueError):
    """Raised when a JSON episode library is invalid or unsupported."""


@dataclass(frozen=True)
class Episode:
    """One local video file and its best-known episode metadata.

    ``path`` is relative to the media root and always uses forward slashes.
    Season and episode can be left unset for files whose names lack numbering.
    """

    path: str
    title: str
    season: int | None = None
    episode: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.path, str) or not self.path.strip():
            raise ValueError("episode path must be a non-empty relative path")
        normalized_path = PurePosixPath(self.path)
        if normalized_path.is_absolute() or ".." in normalized_path.parts or re.match(r"^[A-Za-z]:", self.path):
            raise ValueError("episode path must stay relative to the media root")
        if not isinstance(self.title, str) or not self.title.strip():
            raise ValueError("episode title must be a non-empty string")
        if (self.season is None) != (self.episode is None):
            raise ValueError("season and episode must either both be set or both be unset")
        for label, value in (("season", self.season), ("episode", self.episode)):
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
                raise ValueError(f"{label} must be a positive integer")


def episode_sort_key(episode: Episode) -> tuple[Any, ...]:
    """Sort numbered episodes chronologically, then unnumbered files by title."""

    if episode.season is not None and episode.episode is not None:
        return (0, episode.season, episode.episode, episode.title.casefold(), episode.path.casefold())
    return (1, episode.title.casefold(), episode.path.casefold())


def sort_episodes(episodes: Iterable[Episode]) -> list[Episode]:
    """Return episodes in stable chronological order."""

    return sorted(episodes, key=episode_sort_key)


def format_episode_label(episode: Episode) -> str:
    """Format a numbered episode as ``S01E01: Title`` for on-screen display."""

    if episode.season is None or episode.episode is None:
        return episode.title
    return f"S{episode.season:02d}E{episode.episode:02d}: {episode.title}"


def load_episode_title_lookup(
    lookup_path: str | Path | None = None,
) -> dict[tuple[int, int], str]:
    """Load the local season/episode title table, or an empty table if absent."""

    source = Path(lookup_path) if lookup_path is not None else DEFAULT_TITLE_LOOKUP_PATH
    try:
        with source.open("r", encoding="utf-8") as lookup_file:
            payload = json.load(lookup_file)
    except FileNotFoundError:
        LOGGER.warning("Episode title lookup is missing: %s", source)
        return {}
    except json.JSONDecodeError as error:
        raise LibraryError(f"invalid JSON in episode title lookup {source}: {error}") from error

    if not isinstance(payload, dict) or payload.get("version") != TITLE_LOOKUP_VERSION:
        raise LibraryError("unsupported or invalid episode title lookup format")
    raw_episodes = payload.get("episodes")
    if not isinstance(raw_episodes, list):
        raise LibraryError("episode title lookup 'episodes' must be a list")

    titles: dict[tuple[int, int], str] = {}
    for index, record in enumerate(raw_episodes):
        if not isinstance(record, dict):
            raise LibraryError(f"episode title at index {index} must be an object")
        season = record.get("season")
        episode_number = record.get("episode")
        title = record.get("title")
        if (
            isinstance(season, bool)
            or not isinstance(season, int)
            or season < 1
            or isinstance(episode_number, bool)
            or not isinstance(episode_number, int)
            or episode_number < 1
            or not isinstance(title, str)
            or not title.strip()
        ):
            raise LibraryError(f"invalid episode title record at index {index}")
        key = (season, episode_number)
        if key in titles:
            raise LibraryError(f"duplicate episode title entry S{season:02d}E{episode_number:02d}")
        titles[key] = title.strip()
    return titles


def _season_from_directories(directories: Iterable[str]) -> int | None:
    for directory in reversed(tuple(directories)):
        match = _SEASON_DIRECTORY_PATTERN.fullmatch(directory.strip())
        if match:
            return int(match.group(1))
    return None


def parse_episode_filename(filename: str, directories: Iterable[str] = ()) -> tuple[int | None, int | None, str]:
    """Infer season, episode, and display title from a filename and its folders."""

    stem = Path(filename).stem
    season = None
    episode_number = None
    title_stem = stem

    for pattern in _EPISODE_PATTERNS:
        match = pattern.search(stem)
        if match:
            season = int(match.group("season"))
            episode_number = int(match.group("episode"))
            title_stem = f"{stem[:match.start()]} {stem[match.end():]}"
            break

    if season is None:
        folder_season = _season_from_directories(directories)
        if folder_season is not None:
            episode_match = re.search(r"\bE(?:pisode)?[\s._-]*(\d{1,3})\b", stem, re.IGNORECASE)
            if episode_match:
                season = folder_season
                episode_number = int(episode_match.group(1))
                title_stem = f"{stem[:episode_match.start()]} {stem[episode_match.end():]}"

    title = re.sub(r"[\s._-]+", " ", title_stem).strip()
    title = re.sub(r"\s+", " ", title)
    if not title:
        title = stem.strip() or filename
    return season, episode_number, title


def scan_directory(
    media_root: str | Path,
    title_lookup: Mapping[tuple[int, int], str] | None = None,
    *,
    fail_on_error: bool = False,
) -> list[Episode]:
    """Recursively scan a media directory and return supported video files.

    Unreadable subdirectories are skipped with a warning unless
    ``fail_on_error`` is true. A missing root or a path that is not a directory
    is reported to the caller.
    """

    root = Path(media_root).expanduser().resolve()
    if not root.exists():
        raise FileNotFoundError(f"media directory does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"media path is not a directory: {root}")
    titles = load_episode_title_lookup() if title_lookup is None else title_lookup

    def log_walk_error(error: OSError) -> None:
        if fail_on_error:
            LOGGER.warning("Media directory scan failed: %s", error)
            raise error
        LOGGER.warning("Skipping unreadable directory: %s", error)

    episodes: list[Episode] = []
    for current_root, directories, filenames in os.walk(root, onerror=log_walk_error):
        directories.sort(key=str.casefold)
        for filename in filenames:
            file_path = Path(current_root, filename)
            if file_path.suffix.casefold() not in VIDEO_EXTENSIONS:
                continue
            try:
                if not file_path.is_file():
                    continue
                relative_path = file_path.relative_to(root).as_posix()
                parent_directories = file_path.parent.relative_to(root).parts
                season, episode_number, title = parse_episode_filename(filename, parent_directories)
                if season is not None and episode_number is not None:
                    title = titles.get((season, episode_number), title)
                episodes.append(
                    Episode(
                        path=relative_path,
                        title=title,
                        season=season,
                        episode=episode_number,
                    )
                )
            except (OSError, ValueError) as error:
                LOGGER.warning("Skipping invalid media file %s: %s", file_path, error)

    return sort_episodes(episodes)


def save_library(episodes: Iterable[Episode], library_path: str | Path) -> None:
    """Write a versioned JSON library atomically, creating parent directories."""

    destination = Path(library_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": LIBRARY_VERSION,
        "episodes": [asdict(episode) for episode in sort_episodes(episodes)],
    }
    temporary_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=destination.parent, delete=False
        ) as temporary_file:
            temporary_path = temporary_file.name
            json.dump(payload, temporary_file, indent=2, ensure_ascii=False)
            temporary_file.write("\n")
        os.replace(temporary_path, destination)
    finally:
        if temporary_path is not None and os.path.exists(temporary_path):
            os.unlink(temporary_path)


def load_library(library_path: str | Path) -> list[Episode]:
    """Load and validate a versioned JSON episode library."""

    source = Path(library_path)
    try:
        with source.open("r", encoding="utf-8") as library_file:
            payload = json.load(library_file)
    except json.JSONDecodeError as error:
        raise LibraryError(f"invalid JSON in episode library {source}: {error}") from error

    if not isinstance(payload, dict):
        raise LibraryError("episode library must contain a JSON object")
    if payload.get("version") != LIBRARY_VERSION:
        raise LibraryError(f"unsupported episode library version: {payload.get('version')!r}")
    raw_episodes = payload.get("episodes")
    if not isinstance(raw_episodes, list):
        raise LibraryError("episode library 'episodes' must be a list")

    episodes: list[Episode] = []
    for index, raw_episode in enumerate(raw_episodes):
        if not isinstance(raw_episode, dict):
            raise LibraryError(f"episode at index {index} must be a JSON object")
        try:
            episodes.append(Episode(**raw_episode))
        except (TypeError, ValueError) as error:
            raise LibraryError(f"invalid episode at index {index}: {error}") from error
    return sort_episodes(episodes)


def refresh_library_if_changed(media_root: str | Path, library_path: str | Path) -> bool:
    """Rebuild the JSON library when its episode records differ from the media scan."""

    try:
        scanned_episodes = scan_directory(media_root, fail_on_error=True)
    except OSError as error:
        LOGGER.warning("Could not scan media directory; retaining the last valid library: %s", error)
        try:
            load_library(library_path)
        except FileNotFoundError:
            save_library([], library_path)
            return True
        except LibraryError as library_error:
            LOGGER.warning("Episode library is invalid and will be reset: %s", library_error)
            save_library([], library_path)
            return True
        return False

    try:
        cached_episodes = load_library(library_path)
    except FileNotFoundError:
        cached_episodes = None
    except LibraryError as error:
        LOGGER.warning("Episode library is invalid and will be rebuilt: %s", error)
        cached_episodes = None

    if cached_episodes == scanned_episodes:
        return False

    save_library(scanned_episodes, library_path)
    LOGGER.info("Rebuilt episode library with %d episode(s)", len(scanned_episodes))
    return True
