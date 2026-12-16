"""MPV-independent episode selection and navigation logic."""

from __future__ import annotations

import random
from collections.abc import Iterable

from player.episodes import Episode, sort_episodes
from player.shuffle import ShuffleQueue


class PlaybackController:
    """Select episodes and maintain navigation history without playing media."""

    def __init__(
        self,
        episodes: Iterable[Episode],
        shuffle_enabled: bool = False,
        random_source: random.Random | None = None,
    ):
        self._episodes = sort_episodes(episodes)
        paths = [episode.path for episode in self._episodes]
        if len(paths) != len(set(paths)):
            raise ValueError("episode paths must be unique in a playback library")

        self._shuffle = ShuffleQueue(self._episodes, random_source)
        self._shuffle_enabled = shuffle_enabled
        self._history: list[Episode] = []
        self._history_shuffle_modes: list[bool] = []
        self._history_index = -1

    @property
    def current_episode(self) -> Episode | None:
        """The currently selected episode, or ``None`` before playback starts."""

        if self._history_index < 0:
            return None
        return self._history[self._history_index]

    @property
    def shuffle_enabled(self) -> bool:
        """Whether next-episode selection currently uses shuffle mode."""

        return self._shuffle_enabled

    @property
    def history(self) -> tuple[Episode, ...]:
        """Episodes visited on the active navigation path, including the current one."""

        return tuple(self._history)

    @property
    def history_index(self) -> int:
        """Index of the current selection in the navigation history."""

        return self._history_index

    def start(self) -> Episode | None:
        """Select the first chronological episode when playback has not started."""

        if self.current_episode is not None:
            return self.current_episode
        if not self._episodes:
            return None
        return self._record(self._episodes[0])

    def next_episode(self) -> Episode | None:
        """Advance along history or select the next episode in the active mode."""

        if not self._episodes:
            return None
        if self.current_episode is None:
            return self.start()
        if self._history_index < len(self._history) - 1:
            next_index = self._history_index + 1
            if self._history_shuffle_modes[next_index] == self._shuffle_enabled:
                self._history_index = next_index
                return self.current_episode

            selected = self._select_next_for_mode(self.current_episode)
            if selected is None:
                return None
            if self._history[next_index].path == selected.path:
                self._history_index = next_index
                self._history_shuffle_modes[next_index] = self._shuffle_enabled
                return self.current_episode

            del self._history[next_index:]
            del self._history_shuffle_modes[next_index:]
        else:
            selected = self._select_next_for_mode(self.current_episode)
        if selected is None:
            return None
        return self._record(selected)

    def previous_episode(self) -> Episode | None:
        """Return to the previous visited episode, or ``None`` at history start."""

        if self._history_index <= 0:
            return None
        self._history_index -= 1
        return self.current_episode

    def set_shuffle(self, enabled: bool) -> Episode | None:
        """Toggle shuffle for future selections without changing the current episode."""

        if not isinstance(enabled, bool):
            raise TypeError("shuffle state must be a bool")
        if enabled != self._shuffle_enabled:
            self._shuffle_enabled = enabled
            self._shuffle.reset(self._episodes, current=self.current_episode if enabled else None)
        return self.current_episode

    def first_episode(self) -> Episode | None:
        """Select the first chronological episode while preserving shuffle mode."""

        if not self._episodes:
            return None
        first = self._episodes[0]
        if self.current_episode == first:
            return first
        if self._shuffle_enabled:
            self._shuffle.reset(self._episodes, current=first)
        return self._record(first)

    def select_episode_path(self, path: str) -> Episode | None:
        """Select an episode by its media-relative path, if it is in the library."""

        selected = next((episode for episode in self._episodes if episode.path == path), None)
        if selected is None:
            return None
        if self._shuffle_enabled:
            self._shuffle.reset(self._episodes, current=selected)
        return self._record(selected)

    def restore_history(self, paths: Iterable[str], history_index: int) -> None:
        """Restore known paths from saved history, ignoring episodes no longer available."""

        episodes_by_path = {episode.path: episode for episode in self._episodes}
        restored: list[Episode] = []
        restored_index = -1
        for saved_index, path in enumerate(paths):
            episode = episodes_by_path.get(path)
            if episode is not None:
                restored.append(episode)
                if saved_index <= history_index:
                    restored_index = len(restored) - 1
        self._history = restored
        self._history_shuffle_modes = [self._shuffle_enabled] * len(restored)
        self._history_index = restored_index
        if self._shuffle_enabled:
            self._shuffle.reset(self._episodes, current=self.current_episode)

    def _record(self, episode: Episode) -> Episode:
        if self._history_index < len(self._history) - 1:
            del self._history[self._history_index + 1:]
            del self._history_shuffle_modes[self._history_index + 1:]
        self._history.append(episode)
        self._history_shuffle_modes.append(self._shuffle_enabled)
        self._history_index = len(self._history) - 1
        return episode

    def _select_next_for_mode(self, current: Episode) -> Episode | None:
        if self._shuffle_enabled:
            return self._shuffle.next_episode(current)
        current_index = next(
            index for index, episode in enumerate(self._episodes) if episode.path == current.path
        )
        return self._episodes[(current_index + 1) % len(self._episodes)]
