import random
import unittest

from player.episodes import Episode
from player.shuffle import ShuffleQueue


def make_episodes(count):
    return [Episode(f"S01E{number:02}.mp4", f"Episode {number}", 1, number) for number in range(1, count + 1)]


class ShuffleQueueTests(unittest.TestCase):
    def test_draws_each_episode_once_before_refilling(self):
        episodes = make_episodes(5)
        queue = ShuffleQueue(episodes, random.Random(12))

        first_cycle = [queue.next_episode() for _ in episodes]

        self.assertEqual(set(first_cycle), set(episodes))
        self.assertEqual(queue.remaining_count, 0)
        self.assertIn(queue.next_episode(), episodes)

    def test_reset_excludes_current_episode_from_first_cycle(self):
        episodes = make_episodes(4)
        current = episodes[0]
        queue = ShuffleQueue(episodes, random.Random(4))
        queue.reset(episodes, current=current)

        draws = [queue.next_episode(current=current) for _ in range(3)]

        self.assertEqual(len(set(draws)), 3)
        self.assertNotIn(current, draws)

    def test_single_episode_returns_current_instead_of_none(self):
        only_episode = make_episodes(1)[0]
        queue = ShuffleQueue([only_episode], random.Random(3))

        self.assertEqual(queue.next_episode(current=only_episode), only_episode)

    def test_rejects_duplicate_paths(self):
        episode = make_episodes(1)[0]
        duplicate = Episode(episode.path, "Another title", 1, 2)

        with self.assertRaises(ValueError):
            ShuffleQueue([episode, duplicate])


if __name__ == "__main__":
    unittest.main()