"""Random episode selection without repeats inside a shuffle cycle."""

from __future__ import annotations

import random
from collections.abc import Iterable

from player.episodes import Episode, sort_episodes


class ShuffleQueue:
    """Draw episodes from a shuffled bag, refilling only after it is exhausted."""

    def __init__(self, episodes: Iterable[Episode], random_source: random.Random | None = None):
        self._random = random_source or random.Random()
        self._episodes: list[Episode] = []
        self._remaining: list[Episode] = []
        self.reset(episodes)

    @property
    def remaining_count(self) -> int:
        """Number of episodes left in the current shuffled bag."""

        return len(self._remaining)

    def reset(self, episodes: Iterable[Episode], current: Episode | None = None) -> None:
        """Start a new cycle, optionally excluding the currently playing episode."""

        self._episodes = sort_episodes(episodes)
        paths = [episode.path for episode in self._episodes]
        if len(paths) != len(set(paths)):
            raise ValueError("episode paths must be unique in a shuffle queue")
        self._remaining = [episode for episode in self._episodes if episode != current]
        self._random.shuffle(self._remaining)

    def next_episode(self, current: Episode | None = None) -> Episode | None:
        """Return the next randomized episode, avoiding repeats until refill."""

        self._remaining = [episode for episode in self._remaining if episode != current]
        if not self._remaining:
            self._remaining = [episode for episode in self._episodes if episode != current]
            self._random.shuffle(self._remaining)
        if not self._remaining:
            return current
        return self._remaining.pop()
