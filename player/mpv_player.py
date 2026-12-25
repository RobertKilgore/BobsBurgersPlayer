"""MPV playback adapter for the episode-selection controller."""

from __future__ import annotations

import logging
import math
import shutil
import subprocess
import threading
import time
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from player.episodes import Episode, format_episode_label
from player.mpv_ipc import MpvIpcPlayer
from player.playback import PlaybackController
from player.state import PlaybackState, PlaybackStateStore


LOGGER = logging.getLogger(__name__)
STATE_SAVE_INTERVAL_SECONDS = 5.0
PREVIOUS_RESTART_THRESHOLD_SECONDS = 5.0
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EDITING_MARKER = PROJECT_ROOT / "data" / "editing_mode.marker"


class MpvPlayback:
    """Play selected local episodes through python-mpv/libmpv."""

    MISSING_MEDIA_RETRY_ATTEMPTS = 3
    MISSING_MEDIA_RETRY_SECONDS = 3.0
    MISSING_MEDIA_DISPLAY_MS = 60_000

    def __init__(
        self,
        episodes: list[Episode],
        media_directory: str | Path,
        state_store: PlaybackStateStore,
        mpv_instance: Any | None = None,
        mpv_executable: str | Path | None = None,
        editing_marker_path: str | Path | None = None,
        clock: Callable[[], float] = time.monotonic,
        pause_display_seconds: float = 60.0,
        display_off: Callable[[], None] | None = None,
        display_on: Callable[[], None] | None = None,
    ):
        self._episodes = tuple(episodes)
        self._media_directory = Path(media_directory).expanduser().resolve()
        self._state_store = state_store
        self._clock = clock
        self._lock = threading.RLock()
        self._shutdown = threading.Event()
        self._pause_display_seconds = max(0.0, float(pause_display_seconds))
        self._display_off = display_off or self._linux_display_off
        self._display_on = display_on or self._linux_display_on
        self._display_sleep_timer: threading.Timer | None = None
        self._display_sleeping = False
        self._last_save_time = float("-inf")
        self._position_seconds = 0.0
        self._pending_seek: float | None = None
        self._pending_notification: str | None = None
        self._duration_seconds: float | None = None
        self._speed_boost_enabled = False
        self._eof_advance_pending = False
        self._last_eof_advance_time = float("-inf")
        self._editing_marker_path = Path(editing_marker_path) if editing_marker_path is not None else DEFAULT_EDITING_MARKER
        self._missing_attempts: dict[str, int] = {}
        self._missing_retry_timer: threading.Timer | None = None
        saved_state = state_store.load()
        self.controller = PlaybackController(self._episodes, shuffle_enabled=saved_state.shuffle_enabled)
        self.controller.restore_history(saved_state.history_paths, saved_state.history_index)

        if self.controller.current_episode is None and saved_state.current_episode_path is not None:
            self.controller.select_episode_path(saved_state.current_episode_path)
        current = self.controller.current_episode
        self._position_seconds = (
            saved_state.position_seconds
            if current is not None and current.path == saved_state.current_episode_path
            else 0.0
        )
        self._volume_percent = saved_state.volume_percent

        if mpv_instance is None:
            self._linux_display_disable_auto_sleep()
            self._mpv = self._create_mpv(mpv_executable)
        else:
            self._mpv = mpv_instance
        self._mpv.volume = self._volume_percent
        self._register_callbacks()
        self._watchdog_thread = None
        if mpv_instance is None:
            self._watchdog_thread = threading.Thread(
                target=self._eof_watchdog,
                name="MpvEofWatchdog",
                daemon=True,
            )
            self._watchdog_thread.start()

    @staticmethod
    def _create_mpv(executable: str | Path | None = None) -> MpvIpcPlayer:
        return MpvIpcPlayer(executable=executable, fullscreen=True)

    def _register_callbacks(self) -> None:
        self._mpv.event_callback("end-file")(self._on_end_file)
        self._mpv.event_callback("file-loaded")(self._on_file_loaded)
        self._mpv.event_callback("shutdown")(self._on_shutdown)
        self._mpv.property_observer("time-pos")(self._on_time_position)
        self._mpv.property_observer("eof-reached")(self._on_eof_reached)
        self._mpv.property_observer("duration")(self._on_duration)
        self._mpv.property_observer("volume")(self._on_volume)
        self._mpv.on_key_press("SPACE")(self.toggle_pause)
        self._mpv.on_key_press("RIGHT")(self.next_episode)
        self._mpv.on_key_press("LEFT")(self.previous_episode)
        self._mpv.on_key_press("HOME")(self.first_episode)
        self._mpv.on_key_press("s")(self.toggle_shuffle)
        self._mpv.on_key_press("f")(self.skip_forward_30)
        self._mpv.on_key_press("x")(self.toggle_10x_speed)
        self._mpv.on_key_press("q")(self.enter_editing_mode)
        self._mpv.on_key_press("ESC")(self.enter_editing_mode)
        self._mpv.on_key_press("Ctrl+Alt+r")(self.enter_editing_mode)
        self._mpv.on_key_press("+")(lambda: self.adjust_volume(5))
        self._mpv.on_key_press("-")(lambda: self.adjust_volume(-5))

    @property
    def current_episode(self) -> Episode | None:
        return self.controller.current_episode

    def start(self) -> Episode | None:
        """Begin the saved episode, resuming its saved position when possible."""

        with self._lock:
            self._cancel_missing_media_retry()
            if not self._episodes or not self._has_available_media():
                self._mpv.show_text("NO CONTENT TO LOAD", duration_ms=self.MISSING_MEDIA_DISPLAY_MS)
                return None
            episode = self.controller.current_episode or self.controller.start()
            if episode is not None:
                self._play_episode(episode, self._position_seconds)
            return episode

    def next_episode(self) -> Episode | None:
        with self._lock:
            episode = self.controller.next_episode()
            if episode is not None:
                self._play_episode(episode, 0.0)
            return episode

    def previous_episode(self) -> Episode | None:
        with self._lock:
            current = self.controller.current_episode
            get_time_position = getattr(self._mpv, "get_time_position", None)
            if current is not None and callable(get_time_position):
                position = get_time_position()
                if isinstance(position, (int, float)) and not isinstance(position, bool) and math.isfinite(position):
                    self._position_seconds = max(0.0, float(position))
            if current is not None and self._position_seconds > PREVIOUS_RESTART_THRESHOLD_SECONDS:
                self._play_episode(current, 0.0)
                return current

            episode = self.controller.previous_episode()
            if episode is not None:
                self._play_episode(episode, 0.0)
            return episode

    def first_episode(self) -> Episode | None:
        with self._lock:
            episode = self.controller.first_episode()
            if episode is not None:
                self._play_episode(episode, 0.0)
            return episode

    def set_shuffle(self, enabled: bool) -> Episode | None:
        with self._lock:
            changed = enabled != self.controller.shuffle_enabled
            episode = self.controller.set_shuffle(enabled)
            if changed:
                status = "SHUFFLE ON" if enabled else "SHUFFLE OFF"
                self._mpv.show_text(status, duration_ms=2500)
            self._save_state(force=True)
            return episode

    def toggle_shuffle(self) -> bool:
        enabled = not self.controller.shuffle_enabled
        self.set_shuffle(enabled)
        return enabled

    def skip_forward_30(self) -> None:
        """Seek forward thirty seconds for playback debugging."""

        self._mpv.seek(30, "relative", "keyframes")
        self._mpv.show_text("SKIP FORWARD 30 SEC", duration_ms=1800)

    def toggle_10x_speed(self) -> bool:
        """Toggle between normal speed and 10x playback for debugging."""

        self._speed_boost_enabled = not self._speed_boost_enabled
        self._mpv.speed = 10.0 if self._speed_boost_enabled else 1.0
        message = "PLAYBACK SPEED 10X" if self._speed_boost_enabled else "PLAYBACK SPEED NORMAL"
        self._mpv.show_text(message, duration_ms=1800)
        return self._speed_boost_enabled

    def toggle_pause(self) -> bool:
        with self._lock:
            paused = not bool(self._mpv.pause)
            self._mpv.pause = paused
            if paused:
                self._schedule_display_sleep()
            else:
                self._wake_display()
            self._save_state(force=True)
            return paused

    def _schedule_display_sleep(self) -> None:
        self._cancel_display_sleep_timer()
        if self._pause_display_seconds <= 0:
            return

        def sleep_display() -> None:
            with self._lock:
                if self._shutdown.is_set() or not bool(self._mpv.pause):
                    return
                try:
                    self._display_off()
                    self._display_sleeping = True
                except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                    LOGGER.warning("Could not turn off the display after pause: %s", error)

        self._display_sleep_timer = threading.Timer(self._pause_display_seconds, sleep_display)
        self._display_sleep_timer.daemon = True
        self._display_sleep_timer.start()

    def _cancel_display_sleep_timer(self) -> None:
        if self._display_sleep_timer is not None:
            self._display_sleep_timer.cancel()
            self._display_sleep_timer = None

    def _wake_display(self) -> None:
        self._cancel_display_sleep_timer()
        if not self._display_sleeping:
            return
        try:
            self._display_on()
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            LOGGER.warning("Could not turn on the display after unpause: %s", error)
        finally:
            self._display_sleeping = False
            current = self.controller.current_episode
            if current is not None:
                self._mpv.show_text(format_episode_label(current), duration_ms=2500)
            self._activate_kiosk_session()

    def set_volume(self, volume: float) -> float:
        if isinstance(volume, bool) or not isinstance(volume, (int, float)) or not math.isfinite(volume):
            raise ValueError("volume must be a finite number")
        value = max(0.0, min(100.0, float(volume)))
        with self._lock:
            self._mpv.volume = value
            self._volume_percent = value
            self._save_state(force=True)
        return value

    def adjust_volume(self, amount: float) -> float:
        return self.set_volume(float(self._mpv.volume) + amount)

    def wait_for_shutdown(self) -> None:
        """Block until MPV shuts down or the application closes the adapter."""

        self._shutdown.wait()

    def close(self) -> None:
        """Save the latest position and terminate MPV cleanly."""

        with self._lock:
            self._save_state(force=True)
            self._cancel_display_sleep_timer()
            self._cancel_missing_media_retry()
            self._wake_display()
            self._shutdown.set()
            self._mpv.terminate()

    def _play_episode(self, episode: Episode, start_position: float) -> None:
        self._cancel_missing_media_retry()
        media_path = self._episode_media_path(episode)
        if not media_path.is_file():
            attempt = self._missing_attempts.get(episode.path, 0) + 1
            self._missing_attempts[episode.path] = attempt
            episode_label = format_episode_label(episode)
            if attempt < self.MISSING_MEDIA_RETRY_ATTEMPTS:
                self._mpv.show_text(
                    f"MEDIA MISSING\nRetry {attempt}/{self.MISSING_MEDIA_RETRY_ATTEMPTS}: {episode_label}",
                    duration_ms=int(self.MISSING_MEDIA_RETRY_SECONDS * 1000),
                )
                self._missing_retry_timer = threading.Timer(
                    self.MISSING_MEDIA_RETRY_SECONDS,
                    self._retry_missing_episode,
                    args=(episode, start_position),
                )
                self._missing_retry_timer.daemon = True
                self._missing_retry_timer.start()
                return

            LOGGER.warning("Episode is missing after %s attempts: %s", attempt, media_path)
            self._mpv.show_text(f"MEDIA MISSING\nSkipping {episode_label}", duration_ms=3000)
            if not self._has_available_media():
                self._mpv.show_text("NO CONTENT TO LOAD", duration_ms=self.MISSING_MEDIA_DISPLAY_MS)
                return
            next_episode = self.controller.next_episode()
            if next_episode is None or next_episode.path == episode.path:
                self._mpv.show_text("NO CONTENT TO LOAD", duration_ms=self.MISSING_MEDIA_DISPLAY_MS)
                return
            self._play_episode(next_episode, 0.0)
            return

        self._missing_attempts.pop(episode.path, None)
        self._position_seconds = max(0.0, start_position)
        self._pending_seek = self._position_seconds if self._position_seconds > 0 else None
        episode_label = format_episode_label(episode)
        self._pending_notification = f"NOW PLAYING\n{episode_label}"
        self._duration_seconds = None
        self._playback_loaded = False
        self._mpv.play(str(media_path), title=episode_label)
        self._save_state(force=True)

    def _episode_media_path(self, episode: Episode) -> Path:
        media_path = (self._media_directory / Path(episode.path)).resolve()
        if not media_path.is_relative_to(self._media_directory):
            raise ValueError(f"episode path escapes media directory: {episode.path}")
        return media_path

    def _has_available_media(self) -> bool:
        return any(self._episode_media_path(episode).is_file() for episode in self._episodes)

    def _retry_missing_episode(self, episode: Episode, start_position: float) -> None:
        with self._lock:
            self._missing_retry_timer = None
            if self._shutdown.is_set() or self.controller.current_episode != episode:
                return
            self._play_episode(episode, start_position)

    def _cancel_missing_media_retry(self) -> None:
        if self._missing_retry_timer is not None:
            self._missing_retry_timer.cancel()
            self._missing_retry_timer = None

    def _on_file_loaded(self, _event: Any) -> None:
        with self._lock:
            self._playback_loaded = True
            if self._pending_seek is not None:
                self._mpv.seek(self._pending_seek, "absolute", "exact")
                self._pending_seek = None
            if self._pending_notification is not None:
                self._mpv.show_text(self._pending_notification, duration_ms=4500)
                self._pending_notification = None

    def _advance_after_eof(self) -> None:
        with self._lock:
            now = self._clock()
            if now - self._last_eof_advance_time < 2.0:
                return
            self._last_eof_advance_time = now
            LOGGER.info("Episode finished; advancing to the next episode")
            self.next_episode()

    def _on_end_file(self, event: Any) -> None:
        event_data = getattr(event, "data", None)
        reason = getattr(event_data, "reason", None) if event_data is not None else None
        if reason not in (0, "eof", "end-of-file"):
            eof_marker = getattr(event_data, "EOF", None)
            if reason != eof_marker:
                return
        self._advance_after_eof()

    def _on_time_position(self, _name: str, value: Any) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return
        with self._lock:
            self._position_seconds = max(0.0, float(value))
            self._save_state(force=False)
            self._check_near_eof()

    def _check_near_eof(self) -> None:
        if not self._playback_loaded:
            return
        if self._duration_seconds is not None and self._duration_seconds > 0:
            if self._position_seconds >= max(0.0, self._duration_seconds - 0.5):
                self._advance_after_eof()

    def _on_eof_reached(self, _name: str, value: Any) -> None:
        if isinstance(value, bool) and value:
            with self._lock:
                self._advance_after_eof()

    def _on_shutdown(self, _event: Any) -> None:
        self._shutdown.set()

    def _save_state(self, force: bool) -> None:
        now = self._clock()
        if not force and now - self._last_save_time < STATE_SAVE_INTERVAL_SECONDS:
            return
        history = self.controller.history
        state = PlaybackState(
            current_episode_path=self.controller.current_episode.path if self.controller.current_episode else None,
            position_seconds=self._position_seconds,
            volume_percent=self._volume_percent,
            shuffle_enabled=self.controller.shuffle_enabled,
            history_paths=tuple(episode.path for episode in history),
            history_index=self.controller.history_index,
        )
        self._state_store.save(state)
        self._last_save_time = now

    def enter_editing_mode(self) -> bool:
        """Stop playback and prevent the appliance supervisor from restarting it."""

        with self._lock:
            try:
                self._editing_marker_path.parent.mkdir(parents=True, exist_ok=True)
                self._editing_marker_path.write_text(
                    "Remove this file to resume Bob's Burgers playback.\n",
                    encoding="utf-8",
                )
            except OSError:
                LOGGER.exception("Could not create editing mode marker")
            self._save_state(force=True)

            recovery_script = Path("/usr/local/sbin/bobs-burgers-recover")
            sudo = shutil.which("sudo")
            if recovery_script.is_file() and sudo:
                try:
                    subprocess.Popen(
                        [sudo, "-n", str(recovery_script)],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                except OSError:
                    LOGGER.exception("Could not start appliance recovery")

            self._shutdown.set()
            self._mpv.terminate()
        return True

    def _on_duration(self, _name: str, value: Any) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return
        with self._lock:
            self._duration_seconds = max(0.0, float(value))

    def _on_volume(self, _name: str, value: Any) -> None:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not 0 <= value <= 100
        ):
            LOGGER.warning("Ignoring invalid MPV volume update: %r", value)
            return
        with self._lock:
            volume = float(value)
            if volume == self._volume_percent:
                return
            self._volume_percent = volume
            self._save_state(force=True)

    def _eof_watchdog(self) -> None:
        """Poll MPV position and duration as a fallback for missed EOF events."""

        LOGGER.info("EOF watchdog started")
        try:
            while not self._shutdown.is_set():
                get_duration = getattr(self._mpv, "get_duration", None)
                get_position = getattr(self._mpv, "get_time_position", None)
                if callable(get_duration) and callable(get_position):
                    try:
                        duration = get_duration()
                        position = get_position()
                        if (
                            isinstance(duration, (int, float))
                            and not isinstance(duration, bool)
                            and isinstance(position, (int, float))
                            and not isinstance(position, bool)
                        ):
                            with self._lock:
                                self._duration_seconds = max(0.0, float(duration))
                                self._position_seconds = max(0.0, float(position))
                                self._check_near_eof()
                    except (OSError, RuntimeError, ValueError):
                        pass
                time.sleep(1.0)
        except Exception:
            LOGGER.exception("Error in EOF watchdog")
        LOGGER.info("EOF watchdog stopped")

    @staticmethod
    def _linux_display_off() -> None:
        if sys.platform.startswith("linux"):
            subprocess.run(["xset", "dpms", "force", "off"], check=False, timeout=3.0)

    @staticmethod
    def _linux_display_disable_auto_sleep() -> None:
        if not sys.platform.startswith("linux"):
            return
        try:
            subprocess.run(["xset", "dpms", "0", "0", "0"], check=True, timeout=3.0)
        except (OSError, subprocess.SubprocessError) as error:
            LOGGER.warning("Could not disable automatic display sleep: %s", error)

    @staticmethod
    def _linux_display_on() -> None:
        if sys.platform.startswith("linux"):
            MpvPlayback._linux_display_disable_auto_sleep()
            subprocess.run(["xset", "dpms", "force", "on"], check=False, timeout=3.0)
            MpvPlayback._activate_kiosk_session()

    @staticmethod
    def _activate_kiosk_session() -> None:
        if not sys.platform.startswith("linux"):
            return
        try:
            wake = subprocess.run(
                ["sudo", "-n", "/usr/local/sbin/bobs-burgers-wake-kiosk"],
                check=False,
                capture_output=True,
                timeout=3.0,
            )
            if wake.returncode == 0:
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
        try:
            result = subprocess.run(
                ["loginctl", "list-sessions", "--no-legend"],
                check=False,
                capture_output=True,
                text=True,
                timeout=3.0,
            )
            for line in result.stdout.splitlines():
                fields = line.split()
                if len(fields) >= 5 and fields[2] == "bobs" and fields[3] == "seat0":
                    subprocess.run(["loginctl", "activate", fields[0]], check=False, timeout=3.0)
                    return
        except (OSError, subprocess.TimeoutExpired):
            pass