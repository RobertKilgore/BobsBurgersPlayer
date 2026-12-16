import json
import tempfile
import unittest
from pathlib import Path

from player.appliance import build_command, load_settings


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


if __name__ == "__main__":
    unittest.main()
