import random
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from player.episodes import Episode
from player.mpv_player import MpvPlayback
from player.state import PlaybackState, PlaybackStateStore


class FakeMpv:
    def __init__(self):
        self.events = {}
        self.observers = {}
        self.key_bindings = {}
        self.played_paths = []
        self.played_titles = []
        self.osd_messages = []
        self.seek_calls = []
        self.pause = False
        self.volume = 50
        self.speed = 1.0
        self.playback_position = 0.0
        self.terminated = False

    def event_callback(self, event_name):
        def register(callback):
            self.events[event_name] = callback
            return callback

        return register

    def property_observer(self, property_name):
        def register(callback):
            self.observers[property_name] = callback
            return callback

        return register

    def on_key_press(self, key):
        def register(callback):
            self.key_bindings[key] = callback
            return callback

        return register

    def play(self, path, title=None):
        self.played_paths.append(path)
        self.played_titles.append(title)

    def show_text(self, text, duration_ms=4000):
        self.osd_messages.append((text, duration_ms))

    def get_time_position(self):
        return self.playback_position

    def seek(self, position, reference, precision):
        self.seek_calls.append((position, reference, precision))

    def terminate(self):
        self.terminated = True

    def emit_eof(self):
        event_data = SimpleNamespace(reason=0, EOF=0)
        self.events["end-file"](SimpleNamespace(data=event_data))

    def emit_file_loaded(self):
        self.events["file-loaded"](SimpleNamespace(data=None))

    def emit_eof_reached(self):
        self.observers["eof-reached"]("eof-reached", True)

    def emit_eof_with_reason(self, reason):
        event_data = SimpleNamespace(reason=reason, EOF="eof")
        self.events["end-file"](SimpleNamespace(data=event_data))

    def emit_duration(self, duration):
        self.observers["duration"]("duration", duration)

    def emit_time_position(self, position):
        self.observers["time-pos"]("time-pos", position)

    def get_duration(self):
        return 0.0


def make_episodes(count):
    return [Episode(f"S01E{number:02}.mp4", f"Episode {number}", 1, number) for number in range(1, count + 1)]


class MpvPlaybackTests(unittest.TestCase):
    def make_runtime(
        self,
        temporary_directory,
        count=3,
        state=None,
        editing_marker_path=None,
        pause_display_seconds=60.0,
        display_off=None,
        display_on=None,
    ):
        root = Path(temporary_directory)
        episodes = make_episodes(count)
        for episode in episodes:
            (root / episode.path).write_bytes(b"video")
        store = PlaybackStateStore(root / "state.json")
        if state is not None:
            store.save(state)
        backend = FakeMpv()
        runtime = MpvPlayback(
            episodes,
            root,
            store,
            backend,
            editing_marker_path=editing_marker_path,
            clock=lambda: 100.0,
            pause_display_seconds=pause_display_seconds,
            display_off=display_off,
            display_on=display_on,
        )
        return runtime, backend, store, episodes

    def test_start_plays_first_episode_and_eof_advances(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, episodes = self.make_runtime(temporary_directory)

            self.assertEqual(runtime.start(), episodes[0])
            backend.emit_file_loaded()
            self.assertEqual(backend.played_titles[0], "S01E01: Episode 1")
            self.assertEqual(backend.osd_messages[0], ("NOW PLAYING\nS01E01: Episode 1", 4500))
            self.assertEqual(runtime.next_episode(), episodes[1])
            backend.emit_eof()

            self.assertEqual(runtime.current_episode, episodes[2])
            self.assertEqual(len(backend.played_paths), 3)

    def test_restores_episode_and_seeks_to_saved_position(self):
        episodes = make_episodes(3)
        saved = PlaybackState(
            current_episode_path=episodes[1].path,
            position_seconds=64.25,
            history_paths=(episodes[0].path, episodes[1].path),
            history_index=1,
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, _episodes = self.make_runtime(
                temporary_directory,
                state=saved,
            )
            runtime.start()
            backend.emit_file_loaded()

            self.assertEqual(runtime.current_episode, episodes[1])
            self.assertEqual(backend.seek_calls, [(64.25, "absolute", "exact")])
            self.assertEqual(backend.osd_messages[0], ("NOW PLAYING\nS01E02: Episode 2", 4500))

    def test_previous_restarts_current_episode_when_more_than_five_seconds_in(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, episodes = self.make_runtime(temporary_directory)
            runtime.start()
            runtime.next_episode()
            backend.playback_position = 5.01

            selected = runtime.previous_episode()

            self.assertEqual(selected, episodes[1])
            self.assertEqual(runtime.current_episode, episodes[1])
            self.assertEqual(Path(backend.played_paths[-1]).name, episodes[1].path)
            self.assertEqual(runtime._position_seconds, 0.0)
            self.assertEqual(runtime.controller.history, (episodes[0], episodes[1]))

    def test_previous_goes_back_in_history_at_exactly_five_seconds(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, episodes = self.make_runtime(temporary_directory)
            runtime.start()
            runtime.next_episode()
            backend.playback_position = 5.0

            selected = runtime.previous_episode()

            self.assertEqual(selected, episodes[0])
            self.assertEqual(runtime.current_episode, episodes[0])

    def test_time_observer_persists_position_and_close_terminates(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, store, episodes = self.make_runtime(temporary_directory)
            runtime.start()
            backend.observers["time-pos"]("time-pos", 18.75)
            runtime.close()

            self.assertTrue(backend.terminated)
            self.assertEqual(store.load().current_episode_path, episodes[0].path)
            self.assertEqual(store.load().position_seconds, 18.75)

    def test_transport_controls_and_volume_are_clamped(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, _episodes = self.make_runtime(temporary_directory)

            self.assertTrue(runtime.toggle_pause())
            self.assertEqual(runtime.set_volume(130), 100)
            self.assertEqual(runtime.adjust_volume(-150), 0)
            self.assertTrue(runtime.toggle_shuffle())
            self.assertEqual(backend.osd_messages[-1], ("SHUFFLE ON", 2500))
            self.assertFalse(runtime.toggle_shuffle())
            self.assertEqual(backend.osd_messages[-1], ("SHUFFLE OFF", 2500))
            runtime.close()

            self.assertTrue(backend.pause)
            self.assertEqual(backend.volume, 0)

    def test_volume_is_restored_and_changes_are_persisted(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, store, _episodes = self.make_runtime(
                temporary_directory,
                state=PlaybackState(volume_percent=37.5),
            )

            self.assertEqual(backend.volume, 37.5)
            runtime.set_volume(62)
            self.assertEqual(store.load().volume_percent, 62)

            backend.observers["volume"]("volume", 44)
            self.assertEqual(store.load().volume_percent, 44)

            runtime.close()

    def test_debug_controls_seek_thirty_seconds_and_toggle_ten_x(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, _episodes = self.make_runtime(temporary_directory)

            runtime.skip_forward_30()
            self.assertEqual(backend.seek_calls, [(30, "relative", "keyframes")])
            self.assertEqual(backend.osd_messages[-1], ("SKIP FORWARD 30 SEC", 1800))

            self.assertTrue(runtime.toggle_10x_speed())
            self.assertEqual(backend.speed, 10.0)
            self.assertEqual(backend.osd_messages[-1], ("PLAYBACK SPEED 10X", 1800))

            self.assertFalse(runtime.toggle_10x_speed())
            self.assertEqual(backend.speed, 1.0)
            self.assertEqual(backend.osd_messages[-1], ("PLAYBACK SPEED NORMAL", 1800))

    def test_manual_stop_does_not_auto_advance(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, episodes = self.make_runtime(temporary_directory)
            runtime.start()
            backend.events["end-file"](SimpleNamespace(data=SimpleNamespace(reason=2, EOF=0)))

            self.assertEqual(runtime.current_episode, episodes[0])
            self.assertEqual(len(backend.played_paths), 1)

    def test_missing_mpv_executable_has_actionable_error(self):
        with self.assertRaisesRegex(RuntimeError, "MPV executable was not found"):
            MpvPlayback._create_mpv("missing-mpv-executable")

    def test_missing_episode_retries_three_times_then_advances(self):
        class FakeTimer:
            instances = []

            def __init__(self, _interval, function, args=()):
                self.function = function
                self.args = args
                self.cancelled = False
                self.instances.append(self)

            def start(self):
                pass

            def cancel(self):
                self.cancelled = True

            def fire(self):
                if not self.cancelled:
                    self.function(*self.args)

        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, episodes = self.make_runtime(temporary_directory)
            (Path(temporary_directory) / episodes[0].path).unlink()
            FakeTimer.instances.clear()

            with patch("player.mpv_player.threading.Timer", FakeTimer):
                runtime.start()
                FakeTimer.instances[-1].fire()
                FakeTimer.instances[-1].fire()

            self.assertEqual(runtime.current_episode, episodes[1])
            self.assertEqual(len(backend.played_paths), 1)
            self.assertEqual(Path(backend.played_paths[0]).name, episodes[1].path)
            self.assertTrue(any("Skipping S01E01" in message for message, _ in backend.osd_messages))

    def test_start_displays_no_content_when_episode_files_are_missing(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, episodes = self.make_runtime(temporary_directory)
            for episode in episodes:
                (Path(temporary_directory) / episode.path).unlink()

            self.assertIsNone(runtime.start())

            self.assertEqual(backend.played_paths, [])
            self.assertEqual(
                backend.osd_messages[-1],
                ("NO CONTENT TO LOAD", MpvPlayback.MISSING_MEDIA_DISPLAY_MS),
            )

    def test_start_displays_no_content_when_library_is_empty(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, _episodes = self.make_runtime(temporary_directory, count=0)

            self.assertIsNone(runtime.start())

            self.assertEqual(backend.played_paths, [])
            self.assertEqual(
                backend.osd_messages[-1],
                ("NO CONTENT TO LOAD", MpvPlayback.MISSING_MEDIA_DISPLAY_MS),
            )

    def test_close_after_mpv_shutdown_still_releases_backend(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, _episodes = self.make_runtime(temporary_directory)
            runtime._on_shutdown(SimpleNamespace(data=None))

            runtime.close()

            self.assertTrue(backend.terminated)

    def test_enter_editing_mode_creates_marker_and_terminates(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            marker = Path(temporary_directory) / "editing_mode.marker"
            runtime, backend, store, _episodes = self.make_runtime(
                temporary_directory,
                editing_marker_path=marker,
            )
            runtime.start()

            self.assertTrue(runtime.enter_editing_mode())

            self.assertTrue(marker.is_file())
            self.assertTrue(backend.terminated)
            self.assertIsNotNone(store.load().current_episode_path)

    def test_linux_eof_end_file_advances_episode_once(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, episodes = self.make_runtime(temporary_directory)

            runtime.start()
            backend.emit_file_loaded()
            backend.emit_eof_with_reason("eof")
            backend.emit_eof_with_reason("eof")

            self.assertEqual(runtime.current_episode, episodes[1])

    def test_eof_reached_property_advances_episode_once(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, episodes = self.make_runtime(temporary_directory)

            runtime.start()
            backend.emit_file_loaded()
            backend.emit_eof_reached()
            backend.emit_eof()

            self.assertEqual(runtime.current_episode, episodes[1])

    def test_duration_near_eof_advances_episode(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            runtime, backend, _store, episodes = self.make_runtime(temporary_directory)

            runtime.start()
            backend.emit_file_loaded()
            backend.emit_duration(30.0)
            backend.emit_time_position(29.6)

            self.assertEqual(runtime.current_episode, episodes[1])

    def test_pause_turns_display_off_and_unpause_wakes_it(self):
        import threading

        with tempfile.TemporaryDirectory() as temporary_directory:
            display_off_called = threading.Event()
            display_on_called = threading.Event()

            def display_off():
                display_off_called.set()

            def display_on():
                display_on_called.set()

            runtime, backend, _store, episodes = self.make_runtime(
                temporary_directory,
                pause_display_seconds=0.05,
                display_off=display_off,
                display_on=display_on,
            )
            runtime.start()

            self.assertTrue(runtime.toggle_pause())
            self.assertTrue(display_off_called.wait(1.0))
            self.assertTrue(runtime._display_sleeping)

            self.assertFalse(runtime.toggle_pause())
            self.assertTrue(display_on_called.is_set())
            self.assertFalse(runtime._display_sleeping)
            self.assertEqual(backend.osd_messages[-1], ("S01E01: Episode 1", 2500))

    def test_linux_display_auto_sleep_timeout_is_disabled(self):
        with patch("player.mpv_player.sys.platform", "linux"), patch(
            "player.mpv_player.subprocess.run"
        ) as run:
            MpvPlayback._linux_display_disable_auto_sleep()

        run.assert_called_once_with(
            ["xset", "dpms", "0", "0", "0"],
            check=True,
            timeout=3.0,
        )

    def test_unpause_before_timeout_cancels_display_sleep(self):
        import threading

        with tempfile.TemporaryDirectory() as temporary_directory:
            display_off_called = threading.Event()

            runtime, _backend, _store, _episodes = self.make_runtime(
                temporary_directory,
                pause_display_seconds=0.5,
                display_off=display_off_called.set,
            )
            runtime.start()

            self.assertTrue(runtime.toggle_pause())
            self.assertFalse(runtime.toggle_pause())
            self.assertFalse(display_off_called.wait(0.1))


if __name__ == "__main__":
    unittest.main()