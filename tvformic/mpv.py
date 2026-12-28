"""MPV-backed implementation of the :mod:`tvformic.playback` Player API."""
from __future__ import annotations

import json
import itertools
import logging
import os
import queue
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from typing import Callable

from .playback import PlaybackStatus

_LOG = logging.getLogger(__name__)
_MAX_IPC_LINE = 65536
_STAGING_MONITOR = 'TVFORMIC-VIRTUAL'


def _fullscreen_screen_option(monitors: str) -> str | None:
    """Select the sole physical monitor when tv-formic's staging output exists."""
    rows = []
    for line in monitors.splitlines():
        match = re.match(r'^\s*(\d+):\s+(\S+)', line)
        if match:
            rows.append((int(match.group(1)), match.group(2).lstrip('+')))
    virtual = [index for index, name in rows if name == _STAGING_MONITOR]
    physical = [index for index, name in rows if name != _STAGING_MONITOR]
    if len(virtual) == 1 and len(physical) == 1:
        return f'--fs-screen={physical[0]}'
    return None


def _staging_monitor_fullscreen_option() -> str | None:
    """Ask XRandR for the connected/staging monitor order, if available."""
    if not os.environ.get('DISPLAY'):
        return None
    xrandr = shutil.which('xrandr')
    local = os.path.join(os.path.expanduser('~'), '.local', 'bin', 'xrandr')
    if not xrandr and os.path.isfile(local) and os.access(local, os.X_OK):
        xrandr = local
    if not xrandr:
        return None
    try:
        result = subprocess.run([xrandr, '--listmonitors'], check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return _fullscreen_screen_option(result.stdout)


class MPVPlayer:
    """Run one isolated fullscreen mpv process and inspect it over private IPC.

    ``source`` follows the controller's channel shape: it must contain an
    ``engine`` key and a ``url`` key. The URL is passed as one argv item and is
    never included in a status or error message.
    """

    def __init__(
        self,
        executable: str = "mpv",
        *,
        startup_timeout: float = 25.0,
        ipc_timeout: float = 0.2,
        clock: Callable[[], float] = time.monotonic,
        popen: Callable = subprocess.Popen,
    ) -> None:
        self._executable = executable
        self._startup_timeout = startup_timeout
        self._ipc_timeout = ipc_timeout
        self._clock = clock
        self._popen = popen
        self._process: subprocess.Popen | None = None
        self._tempdir: tempfile.TemporaryDirectory | None = None
        self._socket_path: str | None = None
        self._source: dict | None = None
        self._started_at = 0.0
        self._status = PlaybackStatus("stopped")
        self._action_handler: Callable[[str], None] | None = None
        self._event_socket: socket.socket | None = None
        self._event_thread: threading.Thread | None = None
        self._action_queue: queue.Queue[str | None] | None = None
        self._action_thread: threading.Thread | None = None
        self._reader_stop: threading.Event | None = None
        self._request_ids = itertools.count(1)

    def set_action_handler(self, callback: Callable[[str], None] | None) -> None:
        """Set callback receiving ``home``, ``back``, ``menu``, and channel actions.

        Callbacks run on a dedicated daemon worker, never on a thread performing
        an mpv IPC request or waiting for the child process.
        """
        self._action_handler = callback
        if callback is not None and self._process is not None and self._event_thread is None:
            self._start_event_reader()

    def play(self, source: dict) -> None:
        self._stop_process()
        self._source = dict(source) if isinstance(source, dict) else None
        url = self._source.get("url") if self._source else None
        if not isinstance(url, str) or not url or "engine" not in self._source:
            self._status = PlaybackStatus("unavailable", "invalid_source")
            return
        if shutil.which(self._executable) is None and os.path.sep not in self._executable:
            _LOG.warning("mpv is not installed or not on PATH; install mpv to enable playback")
            self._status = PlaybackStatus("unavailable", "mpv_unavailable")
            return

        try:
            # Keep the socket path private and below sockaddr_un's path limit.
            self._tempdir = tempfile.TemporaryDirectory(prefix="tvformic-mpv-")
            os.chmod(self._tempdir.name, 0o700)
            self._socket_path = os.path.join(self._tempdir.name, "ipc.sock")
            fullscreen_screen = _staging_monitor_fullscreen_option()
            input_conf = os.path.join(self._tempdir.name, "input.conf")
            with open(input_conf, "w", encoding="utf-8") as config:
                config.write(
                    "HOME script-message tvformic home\n"
                    "ESC script-message tvformic back\n"
                    "m script-message tvformic menu\n"
                    "M script-message tvformic menu\n"
                    "PGUP script-message tvformic channel_up\n"
                    "PGDWN script-message tvformic channel_down\n"
                )
                for digit in range(10):
                    config.write(f'{digit} script-message tvformic digit_{digit}\n')
                    config.write(f'KP{digit} script-message tvformic digit_{digit}\n')
            os.chmod(input_conf, 0o600)
            argv = [
                self._executable,
                "--fullscreen",
                "--force-window=yes",
                "--no-config",
                "--ytdl=no",
                "--input-ipc-server=" + self._socket_path,
                "--input-conf=" + input_conf,
                "--input-default-bindings=no",
                "--cursor-autohide=2000",
                "--osc=no",
                "--osd-level=0",
                *([fullscreen_screen] if fullscreen_screen else []),
                "--",
                url,
            ]
            self._process = self._popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
            )
            self._started_at = self._clock()
            self._status = PlaybackStatus("loading")
            self._start_event_reader()
        except (OSError, ValueError):
            self._cleanup()
            _LOG.warning("mpv failed to start; check that it is installed and executable")
            self._status = PlaybackStatus("unavailable", "mpv_start_failed")

    def stop(self) -> None:
        self._stop_process()
        self._source = None
        self._status = PlaybackStatus("stopped")

    def status(self) -> PlaybackStatus:
        process = self._process
        if process is None:
            return self._status
        try:
            code = process.poll()
        except OSError:
            code = 1
        if code is not None:
            self._stop_process()
            _LOG.warning("mpv exited with status %s", code)
            self._status = PlaybackStatus("unavailable", "mpv_exited")
            return self._status

        idle = self._get_property("idle-active")
        video = self._get_property("video-out-params") if idle is False else None
        if self._has_video_dimensions(video):
            self._status = PlaybackStatus("playing")
        elif idle is True and self._clock() - self._started_at >= self._startup_timeout:
            self._stop_process()
            _LOG.warning("mpv did not start video playback before the startup timeout")
            self._status = PlaybackStatus("unavailable", "playback_unavailable")
        elif self._clock() - self._started_at >= self._startup_timeout:
            failure = "mpv_unresponsive"
            self._stop_process()
            _LOG.warning("mpv did not report video output before the startup timeout")
            self._status = PlaybackStatus("unavailable", failure)
        else:
            self._status = PlaybackStatus("loading")
        return self._status

    @staticmethod
    def _has_video_dimensions(value) -> bool:
        if not isinstance(value, dict):
            return False
        try:
            return int(value.get("w", 0)) > 0 and int(value.get("h", 0)) > 0
        except (TypeError, ValueError):
            return False

    def retry(self) -> None:
        if self._source is not None:
            self.play(self._source)

    def _get_property(self, name: str):
        response = self._ipc({"command": ["get_property", name]})
        if response and response.get("error") == "success":
            return response.get("data")
        return None

    def _start_event_reader(self) -> None:
        path = self._socket_path
        if (path is None or self._action_handler is None or
                not hasattr(socket, 'AF_UNIX')):
            return
        stop_event = threading.Event()
        self._reader_stop = stop_event
        self._action_queue = queue.Queue()
        callback = self._action_handler
        self._action_thread = threading.Thread(
            target=self._dispatch_actions, args=(self._action_queue, stop_event, callback), daemon=True,
            name="tvformic-mpv-actions",
        )
        self._action_thread.start()
        self._event_thread = threading.Thread(
            target=self._read_events, args=(path, self._action_queue, stop_event), daemon=True,
            name="tvformic-mpv-events",
        )
        self._event_thread.start()

    def _read_events(self, path: str, actions: queue.Queue[str | None], stop_event: threading.Event) -> None:
        deadline = self._clock() + self._startup_timeout
        client = None
        while self._process is not None and not stop_event.is_set() and self._clock() < deadline:
            try:
                client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                client.settimeout(self._ipc_timeout)
                client.connect(path)
                break
            except OSError:
                if client is not None:
                    client.close()
                    client = None
                time.sleep(min(0.05, self._ipc_timeout))
        if client is None:
            return
        if stop_event.is_set():
            client.close()
            return
        self._event_socket = client
        try:
            pending = bytearray()
            while self._process is not None and not stop_event.is_set():
                try:
                    data = client.recv(4096)
                except socket.timeout:
                    continue
                if not data:
                    break
                pending.extend(data)
                while b"\n" in pending:
                    line, _, remainder = pending.partition(b"\n")
                    pending = bytearray(remainder)
                    if len(line) > _MAX_IPC_LINE:
                        continue
                    try:
                        event = json.loads(line.decode("utf-8"))
                    except (ValueError, UnicodeError):
                        continue
                    if not isinstance(event, dict) or event.get("event") != "client-message":
                        continue
                    args = event.get("args")
                    if isinstance(args, list) and len(args) == 2 and args[0] == "tvformic":
                        action = args[1]
                        if action in {"home", "back", "menu", "channel_up", "channel_down"} or action in {f'digit_{i}' for i in range(10)}:
                            actions.put(action)
                if len(pending) > _MAX_IPC_LINE:
                    pending.clear()
        except OSError:
            pass
        finally:
            try:
                client.close()
            except OSError:
                pass
            if self._event_socket is client:
                self._event_socket = None

    def _dispatch_actions(
        self,
        actions: queue.Queue[str | None],
        stop_event: threading.Event,
        callback: Callable[[str], None] | None,
    ) -> None:
        while not stop_event.is_set():
            action = actions.get()
            if action is None or stop_event.is_set():
                return
            if callback is not None:
                try:
                    callback(action)
                except Exception:
                    # A controller callback must not kill the IPC worker.
                    continue

    def _ipc(self, payload: dict) -> dict | None:
        path = self._socket_path
        if path is None:
            return None
        try:
            request_id = next(self._request_ids)
            request = dict(payload)
            request["request_id"] = request_id
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(self._ipc_timeout)
                client.connect(path)
                client.sendall((json.dumps(request) + "\n").encode("utf-8"))
                pending = bytearray()
                deadline = time.monotonic() + self._ipc_timeout
                while time.monotonic() < deadline:
                    client.settimeout(max(0.001, deadline - time.monotonic()))
                    chunk = client.recv(4096)
                    if not chunk:
                        return None
                    pending.extend(chunk)
                    while b"\n" in pending:
                        line, _, remainder = pending.partition(b"\n")
                        pending = bytearray(remainder)
                        if len(line) > _MAX_IPC_LINE:
                            continue
                        try:
                            response = json.loads(line.decode("utf-8"))
                        except (ValueError, UnicodeError):
                            continue
                        if isinstance(response, dict) and response.get("request_id") == request_id:
                            return response
                    if len(pending) > _MAX_IPC_LINE:
                        return None
                return None
        except (OSError, ValueError, UnicodeError, json.JSONDecodeError):
            return None

    def _stop_process(self) -> None:
        stop_event = self._reader_stop
        if stop_event is not None:
            stop_event.set()
        event_socket = self._event_socket
        if event_socket is not None:
            try:
                event_socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                event_socket.close()
            except OSError:
                pass
        if self._action_queue is not None:
            self._action_queue.put(None)
        current = threading.current_thread()
        for worker in (self._event_thread, self._action_thread):
            if worker is not None and worker is not current:
                worker.join(timeout=0.5)
        self._event_socket = None
        self._event_thread = None
        self._action_thread = None
        self._action_queue = None
        self._reader_stop = None
        process = self._process
        if process is not None:
            # IPC targets only the process-owned socket; never signal a PID.
            self._ipc({"command": ["quit"]})
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                # This handle came directly from our Popen, so terminate is
                # confined to our own child process.
                try:
                    process.terminate()
                except OSError:
                    pass
                try:
                    process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    try:
                        process.kill()
                    except OSError:
                        pass
                    try:
                        process.wait(timeout=1.0)
                    except subprocess.TimeoutExpired:
                        pass
                    except OSError:
                        pass
                except OSError:
                    pass
            except OSError:
                pass
        self._cleanup()

    def _cleanup(self) -> None:
        self._process = None
        self._socket_path = None
        if self._tempdir is not None:
            self._tempdir.cleanup()
            self._tempdir = None
