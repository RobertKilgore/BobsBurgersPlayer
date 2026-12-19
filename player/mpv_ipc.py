"""Standard-library process and JSON IPC client for the MPV executable."""

from __future__ import annotations

import json
import logging
import os
import queue
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import defaultdict
import ctypes
from ctypes import wintypes
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable


LOGGER = logging.getLogger(__name__)
IPC_CONNECT_TIMEOUT_SECONDS = 10.0
IPC_COMMAND_TIMEOUT_SECONDS = 5.0
_KEY_MESSAGES = {
    "SPACE": "bbp-pause",
    "RIGHT": "bbp-next",
    "LEFT": "bbp-previous",
    "HOME": "bbp-first",
    "s": "bbp-shuffle",
    "f": "bbp-skip-30",
    "x": "bbp-speed-toggle",
    "+": "bbp-volume-up",
    "-": "bbp-volume-down",
    "q": "bbp-editing-mode",
    "ESC": "bbp-editing-mode",
    "Ctrl+Alt+r": "bbp-editing-mode",
}


class MpvIpcPlayer:
    """A small python-mpv-compatible facade over mpv's local JSON IPC."""

    def __init__(
        self,
        executable: str | Path | None = None,
        fullscreen: bool = True,
        connect_timeout: float = IPC_CONNECT_TIMEOUT_SECONDS,
        command_timeout: float = IPC_COMMAND_TIMEOUT_SECONDS,
    ):
        self._command_timeout = command_timeout
        self._write_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending: dict[int, queue.Queue[dict[str, Any] | BaseException]] = {}
        self._event_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._event_callbacks: dict[str, list[Callable[[Any], None]]] = defaultdict(list)
        self._property_handlers: dict[str, list[Callable[[str, Any], None]]] = defaultdict(list)
        self._property_observers: dict[int, Callable[[str, Any], None]] = {}
        self._key_handlers: dict[str, Callable[[], None]] = {}
        self._next_request_id = 1
        self._next_observer_id = 100
        self._closed = threading.Event()
        self._shutdown = threading.Event()
        self._temp_directory = tempfile.TemporaryDirectory(prefix="bobs-burgers-mpv-")
        self._process: subprocess.Popen[bytes] | None = None
        self._stream: Any = None
        self._socket: socket.socket | None = None
        self._pipe_handle: int | None = None

        try:
            self.executable = self._resolve_executable(executable)
            self._ipc_endpoint = self._make_ipc_endpoint()
            input_config = Path(self._temp_directory.name) / "input.conf"
            input_config.write_text(
                "\n".join(
                    f"{key} quit" if message == "quit" else f"{key} script-message {message}"
                    for key, message in _KEY_MESSAGES.items()
                )
                + "\n",
                encoding="utf-8",
            )
            self._process = subprocess.Popen(
                [
                    str(self.executable),
                    "--no-config",
                    "--idle=yes",
                    "--force-window=yes",
                    *(["--vo=gpu", "--gpu-context=x11egl"] if sys.platform.startswith("linux") else []),
                    "--cursor-autohide=always",
                    "--hwdec=auto-safe",
                    "--gpu-hwdec-interop=auto",
                    "--video-sync=audio",
                    "--demuxer-thread=yes",
                    "--framedrop=no",
                    "--vd-lavc-threads=2",
                    f"--fullscreen={'yes' if fullscreen else 'no'}",
                    "--osc=no",
                    "--osd-align-x=center",
                    "--osd-align-y=top",
                    "--osd-margin-y=56",
                    "--osd-font-size=30",
                    "--osd-border-size=2",
                    "--osd-border-style=background-box",
                    "--osd-back-color=#CC151A20",
                    "--osd-color=#FFFFFFFF",
                    "--input-default-bindings=no",
                    "--input-vo-keyboard=yes",
                    f"--input-conf={input_config}",
                    f"--input-ipc-server={self._ipc_endpoint}",
                    "--terminal=no",
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
            )
            self._stream = self._connect(connect_timeout)
        except (OSError, RuntimeError):
            self._cleanup_startup()
            raise

        self._reader_thread = threading.Thread(target=self._read_messages, name="MpvIpcReader", daemon=True)
        self._event_thread = threading.Thread(target=self._dispatch_events, name="MpvIpcEvents", daemon=True)
        self._reader_thread.start()
        self._event_thread.start()

    @staticmethod
    def _resolve_executable(executable: str | Path | None) -> Path:
        if executable is not None:
            requested = Path(executable).expanduser()
            resolved = requested if requested.is_file() else Path(shutil.which(str(executable)) or "")
            if resolved.is_file():
                return resolved.resolve()
            raise RuntimeError(f"MPV executable was not found: {executable}")

        for candidate_name in ("mpv.exe", "mpv.com", "mpv"):
            candidate = shutil.which(candidate_name)
            if candidate:
                return Path(candidate).resolve()

        if os.name == "nt":
            program_files = Path(os.environ.get("ProgramFiles", "C:/Program Files"))
            for candidate in (program_files / "MPV Player" / "mpv.exe", program_files / "MPV Player" / "mpv.com"):
                if candidate.is_file():
                    return candidate
            local_app_data = os.environ.get("LOCALAPPDATA")
            if local_app_data:
                packages = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
                for package in packages.glob("mpv-*/*"):
                    if package.name.casefold() in {"mpv.exe", "mpv.com"} and package.is_file():
                        return package

        raise RuntimeError(
            "MPV executable was not found. Install MPV or pass its path with --mpv."
        )

    def _make_ipc_endpoint(self) -> str:
        token = f"bobs-burgers-{uuid.uuid4().hex}"
        if os.name == "nt":
            return rf"\\.\pipe\{token}"
        return str(Path(self._temp_directory.name) / "mpv.sock")

    def _connect(self, timeout: float) -> Any:
        deadline = time.monotonic() + timeout
        last_error: OSError | None = None
        while time.monotonic() < deadline:
            if self._process is not None and self._process.poll() is not None:
                raise RuntimeError(f"MPV exited during startup with code {self._process.returncode}")
            try:
                if os.name == "nt":
                    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                    wait_named_pipe = kernel32.WaitNamedPipeW
                    wait_named_pipe.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
                    wait_named_pipe.restype = wintypes.BOOL
                    remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))
                    if not wait_named_pipe(self._ipc_endpoint, min(200, remaining_ms)):
                        error_code = ctypes.get_last_error()
                        if error_code == 121:
                            raise TimeoutError("timed out waiting for the MPV named pipe")
                        raise OSError(error_code, "could not wait for MPV named pipe")
                    stream = open(self._ipc_endpoint, "r+b", buffering=0)
                    import msvcrt

                    self._pipe_handle = msvcrt.get_osfhandle(stream.fileno())
                    return stream
                connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                connection.connect(self._ipc_endpoint)
                self._socket = connection
                return connection.makefile("rwb", buffering=0)
            except OSError as error:
                last_error = error
                time.sleep(0.05)
        raise RuntimeError(f"Could not connect to MPV JSON IPC: {last_error}") from last_error

    def _cleanup_startup(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait()
        if self._stream is not None:
            self._stream.close()
        self._temp_directory.cleanup()

    def _request(self, command: list[Any]) -> dict[str, Any]:
        if self._closed.is_set():
            raise RuntimeError("MPV IPC connection is closed")
        reply_queue: queue.Queue[dict[str, Any] | BaseException] = queue.Queue(maxsize=1)
        with self._pending_lock:
            request_id = self._next_request_id
            self._next_request_id += 1
            self._pending[request_id] = reply_queue
        payload = json.dumps({"command": command, "request_id": request_id}, ensure_ascii=False)
        try:
            with self._write_lock:
                self._stream.write((payload + "\n").encode("utf-8"))
                self._stream.flush()
            reply = reply_queue.get(timeout=self._command_timeout)
        except queue.Empty as error:
            raise TimeoutError(f"MPV IPC command timed out: {command[0]}") from error
        except OSError as error:
            raise RuntimeError(f"Could not send MPV IPC command {command[0]}: {error}") from error
        finally:
            with self._pending_lock:
                self._pending.pop(request_id, None)
        if isinstance(reply, BaseException):
            raise RuntimeError(f"MPV IPC connection failed: {reply}") from reply
        if reply.get("error") != "success":
            raise RuntimeError(f"MPV command {command[0]} failed: {reply.get('error')}")
        return reply

    def _read_messages(self) -> None:
        buffer = b""
        try:
            while not self._closed.is_set():
                if os.name == "nt":
                    available = self._available_pipe_bytes()
                    if available <= 0:
                        self._closed.wait(0.01)
                        continue
                    chunk = self._stream.read(available)
                else:
                    ready, _, _ = select.select([self._socket], [], [], 0.05)
                    if not ready:
                        continue
                    chunk = self._socket.recv(65536)
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    self._dispatch_message(line)
        except (OSError, ValueError) as error:
            if not self._closed.is_set():
                LOGGER.debug("MPV IPC reader stopped: %s", error)
        finally:
            self._shutdown.set()
            with self._pending_lock:
                pending = list(self._pending.values())
            for reply_queue in pending:
                try:
                    reply_queue.put_nowait(EOFError("MPV IPC stream closed"))
                except queue.Full:
                    pass
            self._event_queue.put(None)

    def _available_pipe_bytes(self) -> int:
        bytes_available = wintypes.DWORD()
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        peek_named_pipe = kernel32.PeekNamedPipe
        peek_named_pipe.argtypes = [
            wintypes.HANDLE,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.LPVOID,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        peek_named_pipe.restype = wintypes.BOOL
        if not peek_named_pipe(self._pipe_handle, None, 0, None, ctypes.byref(bytes_available), None):
            error_code = ctypes.get_last_error()
            if error_code in (109, 232):
                return 0
            raise OSError(error_code, "could not inspect MPV named pipe")
        return int(bytes_available.value)

    def _dispatch_message(self, line: bytes) -> None:
        try:
            message = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            LOGGER.warning("Ignoring malformed MPV IPC message")
            return
        if "event" in message:
            self._event_queue.put(message)
        elif isinstance(message.get("request_id"), int):
            with self._pending_lock:
                reply_queue = self._pending.get(message["request_id"])
            if reply_queue is not None:
                reply_queue.put(message)

    def _dispatch_events(self) -> None:
        while True:
            message = self._event_queue.get()
            if message is None:
                return
            event_name = message.get("event")
            if event_name == "shutdown":
                self._shutdown.set()
            if event_name == "client-message":
                arguments = message.get("args", [])
                if arguments:
                    for handler in tuple(self._key_handlers.get(arguments[0], ())):
                        self._call_handler(handler)
            if event_name == "property-change":
                handler = self._property_observers.get(message.get("id"))
                if handler is not None:
                    self._call_handler(handler, message.get("name", ""), message.get("data"))
                for property_handler in tuple(self._property_handlers.get(message.get("name", ""), ())):
                    self._call_handler(property_handler, message.get("name", ""), message.get("data"))
            event = self._event_object(message)
            for handler in tuple(self._event_callbacks.get(event_name, ())):
                self._call_handler(handler, event)

    @staticmethod
    def _call_handler(handler: Callable[..., None], *arguments: Any) -> None:
        try:
            handler(*arguments)
        except Exception:
            LOGGER.exception("Error in MPV IPC callback")

    @staticmethod
    def _event_object(message: dict[str, Any]) -> Any:
        event_name = message.get("event")
        if event_name == "end-file":
            data = SimpleNamespace(
                reason=message.get("reason"),
                EOF="eof",
                STOP="stop",
                QUIT="quit",
                ERROR="error",
                REDIRECT="redirect",
            )
        else:
            data = None
        fields = {key: value for key, value in message.items() if key not in {"event", "data"}}
        return SimpleNamespace(event=event_name, data=data, **fields)

    def event_callback(self, event_name: str) -> Callable[[Callable[[Any], None]], Callable[[Any], None]]:
        def register(handler: Callable[[Any], None]) -> Callable[[Any], None]:
            self._event_callbacks[event_name].append(handler)
            self._request(["enable_event", event_name])
            return handler

        return register

    def property_observer(self, property_name: str) -> Callable[[Callable[[str, Any], None]], Callable[[str, Any], None]]:
        def register(handler: Callable[[str, Any], None]) -> Callable[[str, Any], None]:
            self.observe_property(property_name, handler)
            return handler

        return register

    def observe_property(self, property_name: str, handler: Callable[[str, Any], None]) -> None:
        observer_id = self._next_observer_id
        self._next_observer_id += 1
        self._property_observers[observer_id] = handler
        self._request(["observe_property", observer_id, property_name])

    def on_key_press(self, key: str) -> Callable[[Callable[[], None]], Callable[[], None]]:
        message = _KEY_MESSAGES.get(key)

        def register(handler: Callable[[], None]) -> Callable[[], None]:
            if message is None:
                raise ValueError(f"no MPV IPC key mapping configured for {key!r}")
            self._key_handlers[message] = [handler]
            return handler

        return register

    def _get_property(self, name: str) -> Any:
        return self._request(["get_property", name]).get("data")

    def get_time_position(self) -> float | None:
        value = self._get_property("time-pos")
        return None if value is None else float(value)

    def get_duration(self) -> float:
        value = self._get_property("duration")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        return 0.0

    def _set_property(self, name: str, value: Any) -> None:
        self._request(["set_property", name, value])

    @property
    def pause(self) -> bool:
        return bool(self._get_property("pause"))

    @pause.setter
    def pause(self, value: bool) -> None:
        self._set_property("pause", bool(value))

    @property
    def volume(self) -> float:
        return float(self._get_property("volume"))

    @volume.setter
    def volume(self, value: float) -> None:
        self._set_property("volume", value)

    @property
    def speed(self) -> float:
        return float(self._get_property("speed"))

    @speed.setter
    def speed(self, value: float) -> None:
        self._set_property("speed", value)

    def play(self, path: str, title: str | None = None) -> None:
        if title is not None:
            self._request(["set_property", "force-media-title", title])
        self._request(["loadfile", path, "replace"])

    def show_text(self, text: str, duration_ms: int = 4000) -> None:
        self._request(["show-text", text, duration_ms, 1])

    def seek(self, position: float, reference: str, precision: str) -> None:
        self._request(["seek", position, f"{reference}+{precision}"])

    def terminate(self) -> None:
        if self._closed.is_set():
            return
        if self._process is not None and self._process.poll() is None:
            try:
                self._request(["quit"])
            except (RuntimeError, TimeoutError):
                self._process.terminate()
        if self._process is not None:
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.terminate()
                try:
                    self._process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait()
        self._closed.set()
        try:
            self._stream.close()
        except OSError:
            pass
        self._event_queue.put(None)
        if threading.current_thread() is not self._reader_thread:
            self._reader_thread.join(timeout=2)
        if threading.current_thread() is not self._event_thread:
            self._event_thread.join(timeout=2)
        self._temp_directory.cleanup()

    def wait_for_shutdown(self) -> None:
        self._shutdown.wait()
