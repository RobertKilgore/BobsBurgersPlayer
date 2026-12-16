import json
import tempfile
import unittest
from pathlib import Path

from player.appliance import build_command, load_settings
import player.appliance_supervisor as supervisor


class ApplianceSupervisorTests(unittest.TestCase):
    def test_loads_settings_from_json(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "settings.json"
            path.write_text(json.dumps({"media_directory": "/media/test"}), encoding="utf-8")

            self.assertEqual(load_settings(path), {"media_directory": "/media/test"})

    def test_builds_silent_player_command(self):
        settings = {
            "media_directory": "/media/bobs-burgers",
            "library": "/opt/bobs-burgers/data/library.json",
            "state": "/opt/bobs-burgers/data/playback_state.json",
        }

        command = build_command(settings)

        self.assertIn("-m", command)
        self.assertIn("player.app", command)
        self.assertIn("--appliance", command)
        self.assertIn("/media/bobs-burgers", command)

    def test_missing_media_directory_is_rejected(self):
        with self.assertRaises(ValueError):
            build_command({})


class ApplianceEditingModeTests(unittest.TestCase):
    def test_marker_path_is_detectable(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            marker = Path(temporary_directory) / "editing_mode.marker"
            marker.write_text("editing", encoding="utf-8")

            self.assertTrue(supervisor.editing_mode_active(marker))


if __name__ == "__main__":
    unittest.main()
