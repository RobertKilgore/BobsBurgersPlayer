"""Persistent playback state storage."""

from __future__ import annotations

import json
import logging
import math
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
import re


LOGGER = logging.getLogger(__name__)
STATE_VERSION = 1


def _validate_relative_path(path: str, label: str) -> None:
    normalized_path = PurePosixPath(path)
    if (
        not path.strip()
        or normalized_path.is_absolute()
        or ".." in normalized_path.parts
        or re.match(r"^[A-Za-z]:", path)
    ):
        raise ValueError(f"{label} must be a non-empty path relative to the media directory")


@dataclass(frozen=True)
class PlaybackState:
    """The last playback selection and navigation context."""

    current_episode_path: str | None = None
    position_seconds: float = 0.0
    shuffle_enabled: bool = False
    history_paths: tuple[str, ...] = ()
    history_index: int = -1
    volume_percent: float = 100.0

    def __post_init__(self) -> None:
        if self.current_episode_path is not None:
            if not isinstance(self.current_episode_path, str):
                raise ValueError("current episode path must be a string or null")
            _validate_relative_path(self.current_episode_path, "current episode path")
        if (
            isinstance(self.position_seconds, bool)
            or not isinstance(self.position_seconds, (int, float))
            or not math.isfinite(self.position_seconds)
            or self.position_seconds < 0
        ):
            raise ValueError("position must be a finite non-negative number")
        if (
            isinstance(self.volume_percent, bool)
            or not isinstance(self.volume_percent, (int, float))
            or not math.isfinite(self.volume_percent)
            or not 0 <= self.volume_percent <= 100
        ):
            raise ValueError("volume must be a finite number between 0 and 100")
        if not isinstance(self.shuffle_enabled, bool):
            raise ValueError("shuffle state must be a bool")
        if not isinstance(self.history_paths, tuple):
            raise ValueError("history paths must be a tuple")
        for path in self.history_paths:
            if not isinstance(path, str):
                raise ValueError("history paths must contain strings")
            _validate_relative_path(path, "history path")
        if (
            isinstance(self.history_index, bool)
            or not isinstance(self.history_index, int)
            or self.history_index < -1
            or self.history_index >= len(self.history_paths)
            or (not self.history_paths and self.history_index != -1)
        ):
            raise ValueError("history index is outside the saved history")


class PlaybackStateStore:
    """Load and atomically save playback state as versioned JSON."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def load(self) -> PlaybackState:
        """Load state, returning defaults if it is missing or cannot be trusted."""

        try:
            with self.path.open("r", encoding="utf-8") as state_file:
                payload = json.load(state_file)
            if not isinstance(payload, dict) or payload.get("version") != STATE_VERSION:
                raise ValueError("unsupported or invalid playback state format")
            history_paths = payload.get("history_paths", [])
            if not isinstance(history_paths, list):
                raise ValueError("history paths must be a JSON list")
            return PlaybackState(
                current_episode_path=payload.get("current_episode_path"),
                position_seconds=payload.get("position_seconds", 0.0),
                volume_percent=payload.get("volume_percent", 100.0),
                shuffle_enabled=payload.get("shuffle_enabled", False),
                history_paths=tuple(history_paths),
                history_index=payload.get("history_index", -1),
            )
        except FileNotFoundError:
            return PlaybackState()
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as error:
            LOGGER.warning("Ignoring invalid playback state at %s: %s", self.path, error)
            return PlaybackState()

    def save(self, state: PlaybackState) -> None:
        """Atomically write playback state, creating parent directories as needed."""

        if not isinstance(state, PlaybackState):
            raise TypeError("state must be a PlaybackState")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": STATE_VERSION, **asdict(state)}
        temporary_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=self.path.parent, delete=False
            ) as temporary_file:
                temporary_path = temporary_file.name
                json.dump(payload, temporary_file, indent=2)
                temporary_file.write("\n")
            os.replace(temporary_path, self.path)
        finally:
            if temporary_path is not None and os.path.exists(temporary_path):
                os.unlink(temporary_path)
