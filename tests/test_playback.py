import random
import unittest

from player.episodes import Episode
from player.playback import PlaybackController


def make_episodes(count):
    return [Episode(f"S01E{number:02}.mp4", f"Episode {number}", 1, number) for number in range(1, count + 1)]


class PlaybackControllerTests(unittest.TestCase):
    def test_starts_and_advances_in_chronological_order_with_wraparound(self):
        episodes = make_episodes(3)
        controller = PlaybackController(reversed(episodes))

        self.assertEqual(controller.start(), episodes[0])
        self.assertEqual(controller.next_episode(), episodes[1])
        self.assertEqual(controller.next_episode(), episodes[2])
        self.assertEqual(controller.next_episode(), episodes[0])

    def test_previous_then_next_retraces_history(self):
        episodes = make_episodes(4)
        controller = PlaybackController(episodes, random_source=random.Random(8))
        controller.start()
        second = controller.next_episode()
        third = controller.next_episode()

        self.assertEqual(controller.previous_episode(), second)
        self.assertEqual(controller.next_episode(), third)

    def test_new_navigation_after_previous_discards_old_forward_branch(self):
        episodes = make_episodes(4)
        controller = PlaybackController(episodes)
        controller.start()
        controller.next_episode()
        controller.next_episode()
        controller.previous_episode()

        selected = controller.first_episode()

        self.assertEqual(selected, episodes[0])
        self.assertEqual(controller.history, (episodes[0], episodes[1], episodes[0]))
        self.assertEqual(controller.next_episode(), episodes[1])

    def test_toggling_shuffle_keeps_current_and_disabling_restores_chronology(self):
        episodes = make_episodes(4)
        controller = PlaybackController(episodes, random_source=random.Random(9))
        controller.start()
        controller.next_episode()
        current = controller.current_episode

        self.assertEqual(controller.set_shuffle(True), current)
        self.assertTrue(controller.shuffle_enabled)
        self.assertEqual(controller.set_shuffle(False), current)
        self.assertFalse(controller.shuffle_enabled)
        self.assertEqual(controller.next_episode(), episodes[2])

    def test_disabling_shuffle_discards_mismatched_forward_history_on_next(self):
        episodes = [
            Episode("S01E02.mp4", "Episode 1-2", 1, 2),
            Episode("S02E05.mp4", "Episode 2-5", 2, 5),
            Episode("S13E08.mp4", "Episode 13-8", 13, 8),
        ]
        controller = PlaybackController(episodes, shuffle_enabled=True)
        controller.restore_history(
            [episodes[0].path, episodes[2].path, episodes[1].path],
            history_index=1,
        )

        controller.set_shuffle(False)
        self.assertEqual(controller.history, (episodes[0], episodes[2], episodes[1]))
        self.assertEqual(controller.history_index, 1)

        self.assertEqual(controller.next_episode(), episodes[0])
        self.assertEqual(controller.history, (episodes[0], episodes[2], episodes[0]))

    def test_disabling_shuffle_keeps_forward_history_when_it_matches_order(self):
        episodes = make_episodes(3)
        controller = PlaybackController(episodes, shuffle_enabled=True)
        controller.restore_history(
            [episode.path for episode in episodes],
            history_index=0,
        )

        controller.set_shuffle(False)

        self.assertEqual(controller.history, tuple(episodes))
        self.assertEqual(controller.next_episode(), episodes[1])
        self.assertEqual(controller.history, tuple(episodes))

    def test_shuffle_visits_all_other_episodes_before_repeating(self):
        episodes = make_episodes(5)
        controller = PlaybackController(episodes, random_source=random.Random(15))
        controller.start()
        controller.set_shuffle(True)

        first_cycle = [controller.next_episode() for _ in range(len(episodes) - 1)]

        self.assertEqual(len(set(first_cycle)), len(episodes) - 1)
        self.assertNotIn(episodes[0], first_cycle)
        self.assertNotEqual(controller.next_episode(), first_cycle[-1])

    def test_first_episode_preserves_shuffle_setting(self):
        episodes = make_episodes(3)
        controller = PlaybackController(episodes, random_source=random.Random(1))
        controller.start()
        controller.next_episode()
        controller.set_shuffle(True)

        self.assertEqual(controller.first_episode(), episodes[0])
        self.assertTrue(controller.shuffle_enabled)

    def test_empty_library_is_a_no_op(self):
        controller = PlaybackController([])

        self.assertIsNone(controller.start())
        self.assertIsNone(controller.next_episode())
        self.assertIsNone(controller.previous_episode())
        self.assertIsNone(controller.first_episode())

    def test_selects_saved_episode_by_relative_path(self):
        episodes = make_episodes(3)
        controller = PlaybackController(episodes)

        self.assertEqual(controller.select_episode_path(episodes[1].path), episodes[1])
        self.assertIsNone(controller.select_episode_path("missing.mp4"))

    def test_restores_history_and_skips_removed_episodes(self):
        episodes = make_episodes(3)
        controller = PlaybackController(episodes)

        controller.restore_history(
            [episodes[0].path, "removed.mp4", episodes[2].path],
            history_index=2,
        )

        self.assertEqual(controller.history, (episodes[0], episodes[2]))
        self.assertEqual(controller.history_index, 1)
        self.assertEqual(controller.current_episode, episodes[2])


if __name__ == "__main__":
    unittest.main()