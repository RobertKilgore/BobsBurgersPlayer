import threading
import unittest

from player.mpv_ipc import MpvIpcPlayer


class MpvIpcIntegrationTests(unittest.TestCase):
    def test_queries_real_mpv_and_dispatches_a_key_message(self):
        try:
            player = MpvIpcPlayer(fullscreen=False, connect_timeout=3)
        except RuntimeError as error:
            if "MPV executable was not found" in str(error):
                self.skipTest("MPV executable is not installed")
            raise

        key_pressed = threading.Event()
        player.on_key_press("s")(key_pressed.set)
        skip_key_pressed = threading.Event()
        player.on_key_press("f")(skip_key_pressed.set)
        try:
            version = player._get_property("mpv-version")
            self.assertIn("mpv", version.casefold())
            self.assertTrue(player._get_property("force-window"))
            self.assertTrue(player._get_property("idle"))
            player._set_property("force-media-title", "S01E01: Human Flesh")
            player.show_text("S01E01: Human Flesh", duration_ms=250)
            player.speed = 10.0
            self.assertEqual(player.speed, 10.0)
            player.speed = 1.0
            player._request(["keypress", "s"])
            self.assertTrue(key_pressed.wait(2), "MPV key binding did not reach the IPC event handler")
            player._request(["keypress", "f"])
            self.assertTrue(skip_key_pressed.wait(2), "MPV debug key did not reach the IPC event handler")
        finally:
            player.terminate()

        self.assertTrue(player._shutdown.is_set())


if __name__ == "__main__":
    unittest.main()