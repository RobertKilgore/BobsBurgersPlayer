import json
import tempfile
import unittest
from pathlib import Path

from player.state import PlaybackState, PlaybackStateStore


class PlaybackStateStoreTests(unittest.TestCase):
    def test_missing_state_uses_defaults(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = PlaybackStateStore(Path(temporary_directory) / "missing.json")

            self.assertEqual(store.load(), PlaybackState())

    def test_round_trips_resume_and_history_fields(self):
        state = PlaybackState(
            current_episode_path="Season 01/S01E02.mp4",
            position_seconds=92.5,
            volume_percent=67.5,
            shuffle_enabled=True,
            history_paths=("Season 01/S01E01.mp4", "Season 01/S01E02.mp4"),
            history_index=1,
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = PlaybackStateStore(Path(temporary_directory) / "state" / "playback.json")
            store.save(state)

            self.assertEqual(store.load(), state)

    def test_legacy_state_defaults_volume(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "state.json"
            path.write_text(json.dumps({"version": 1}), encoding="utf-8")

            self.assertEqual(PlaybackStateStore(path).load().volume_percent, 100.0)

    def test_corrupt_state_recovers_to_defaults(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "state.json"
            path.write_text("{", encoding="utf-8")

            self.assertEqual(PlaybackStateStore(path).load(), PlaybackState())

    def test_rejects_unsafe_history_path(self):
        with self.assertRaises(ValueError):
            PlaybackState(history_paths=("../outside.mp4",), history_index=0)

    def test_rejects_non_finite_position(self):
        with self.assertRaises(ValueError):
            PlaybackState(position_seconds=float("inf"))

    def test_rejects_volume_outside_range(self):
        with self.assertRaises(ValueError):
            PlaybackState(volume_percent=101)


if __name__ == "__main__":
    unittest.main()