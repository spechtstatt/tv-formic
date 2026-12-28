import json
import os
import socket
import queue
import subprocess
import threading
import unittest
from unittest.mock import patch

from tvformic.mpv import MPVPlayer, _fullscreen_screen_option
from tvformic.playback import PlaybackStatus


class FakeProcess:
    def __init__(self):
        self.returncode = None
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9


class FakeEventSocket:
    def __init__(self, *_args, **_kwargs):
        self.messages = [
            b'{"event":"client-message","args":["tvformic",',
            b'"channel_up"]}\n',
            b"",
        ]

    def settimeout(self, _timeout):
        pass

    def connect(self, _path):
        pass

    def recv(self, _size):
        return self.messages.pop(0)

    def shutdown(self, _how):
        pass

    def close(self):
        pass


class FakeIPCSocket:
    response_chunks = []
    sent_request = None

    def __init__(self, *_args, **_kwargs):
        self.chunks = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def settimeout(self, _timeout):
        pass

    def connect(self, _path):
        pass

    def sendall(self, payload):
        FakeIPCSocket.sent_request = json.loads(payload.decode().strip())
        request_id = FakeIPCSocket.sent_request["request_id"]
        response = json.dumps({"request_id": request_id, "error": "success", "data": 42}).encode() + b"\n"
        FakeIPCSocket.chunks = [
            b'{"event":"property-change","name":"time-pos"}\n',
            response[:13],
            response[13:],
        ]

    def recv(self, _size):
        return FakeIPCSocket.chunks.pop(0)


class MPVPlayerTests(unittest.TestCase):
    def test_selects_physical_monitor_when_staging_monitor_is_first(self):
        output = """Monitors: 2
 0: TVFORMIC-VIRTUAL 1280/340x800/210+1280+0
 1: +HDMI-1 1280/1280x800/800+0+0 HDMI-1
"""
        self.assertEqual(_fullscreen_screen_option(output), "--fs-screen=1")

    def test_keeps_mpv_default_without_one_physical_and_one_staging_monitor(self):
        self.assertIsNone(_fullscreen_screen_option("Monitors: 1\n 0: +HDMI-1 1280/1280x800/800+0+0\n"))
        self.assertIsNone(_fullscreen_screen_option("Monitors: 3\n 0: TVFORMIC-VIRTUAL 1280/340x800/210+1280+0\n 1: +HDMI-1 1280/1280x800/800+0+0\n 2: +DP-1 1280/600x800/400+1280+0\n"))

    def make_player(self, *, clock=lambda: 0.0, startup_timeout=25.0):
        process = FakeProcess()
        captured = {}

        def popen(argv, **kwargs):
            captured["argv"] = argv
            captured["kwargs"] = kwargs
            return process

        which = patch("tvformic.mpv.shutil.which", return_value="/usr/bin/mpv")
        which.start()
        self.addCleanup(which.stop)
        player = MPVPlayer(
            clock=clock,
            startup_timeout=startup_timeout,
            popen=popen,
        )
        player._ipc = lambda _payload: {"error": "success"}
        self.addCleanup(player.stop)
        return player, process, captured

    def test_play_uses_private_socket_and_argument_list_without_leaking_status(self):
        player, _process, captured = self.make_player()
        source = {"engine": "hls", "url": "https://example.test/live?token=secret"}

        player.play(source)

        argv = captured["argv"]
        self.assertIsInstance(argv, list)
        self.assertEqual(argv[-1], source["url"])
        self.assertIn("--fullscreen", argv)
        self.assertIn("--no-config", argv)
        self.assertIn("--ytdl=no", argv)
        self.assertIn("--input-default-bindings=no", argv)
        self.assertNotIn("--input-vo-keyboard=no", argv)
        self.assertIn("--", argv)
        self.assertEqual(captured["kwargs"]["stdin"], subprocess.DEVNULL)
        input_conf = next(arg.split("=", 1)[1] for arg in argv if arg.startswith("--input-conf="))
        self.assertTrue(os.path.isfile(input_conf))
        with open(input_conf, encoding="utf-8") as config:
            self.assertIn("HOME script-message tvformic home", config.read())
        self.assertEqual(player.status(), PlaybackStatus("loading"))
        self.assertNotIn("secret", repr(player.status()))
        player.stop()
        self.assertFalse(os.path.exists(os.path.dirname(input_conf)))

    def test_status_requires_video_dimensions_and_detects_exit_and_timeout(self):
        now = [0.0]
        player, process, _ = self.make_player(clock=lambda: now[0], startup_timeout=2)
        player.play({"engine": "hls", "url": "https://example.test/stream"})
        props = {"idle-active": False, "video-out-params": {"w": 1920, "h": 1080}}
        player._get_property = props.get
        self.assertEqual(player.status(), PlaybackStatus("playing"))
        props["video-out-params"] = {"w": 0, "h": 1080}
        self.assertEqual(player.status(), PlaybackStatus("loading"))
        now[0] = 3.0
        self.assertEqual(player.status(), PlaybackStatus("unavailable", "mpv_unresponsive"))
        self.assertIsNone(player._process)
        self.assertIsNone(player._tempdir)
        self.assertEqual(player._source["url"], "https://example.test/stream")
        player.retry()
        self.assertIsNotNone(player._process)

        exited, exited_process, _ = self.make_player(clock=lambda: now[0])
        exited.play({"engine": "hls", "url": "https://example.test/stream"})
        exited_process.returncode = 1
        self.assertEqual(exited.status(), PlaybackStatus("unavailable", "mpv_exited"))
        self.assertIsNone(exited._process)

    def test_missing_or_unstartable_mpv_reports_safe_failure(self):
        which = patch("tvformic.mpv.shutil.which", return_value=None)
        which.start()
        self.addCleanup(which.stop)
        player = MPVPlayer(popen=lambda *_args, **_kwargs: (_ for _ in ()).throw(FileNotFoundError()))
        source = {"engine": "hls", "url": "https://example.test/?credential=secret"}
        player.play(source)
        self.assertEqual(player.status(), PlaybackStatus("unavailable", "mpv_unavailable"))
        self.assertNotIn("secret", repr(player.status()))

        which.stop()
        which2 = patch("tvformic.mpv.shutil.which", return_value="/usr/bin/mpv")
        which2.start()
        self.addCleanup(which2.stop)
        player.play(source)
        self.assertEqual(player.status(), PlaybackStatus("unavailable", "mpv_start_failed"))
        self.assertNotIn("secret", repr(player.status()))

    def test_retry_relaunches_last_source(self):
        player, _process, captured = self.make_player()
        source = {"engine": "hls", "url": "https://example.test/stream"}
        player.play(source)
        first = captured["argv"]
        player.retry()
        self.assertIsNot(captured["argv"], first)
        self.assertEqual(captured["argv"][-1], source["url"])

    def test_stop_terminates_only_its_owned_child_after_bounded_wait(self):
        player, process, _ = self.make_player()

        def timeout(*, timeout=None):
            raise subprocess.TimeoutExpired("mpv", timeout)

        process.wait = timeout
        player.play({"engine": "hls", "url": "https://example.test/stream"})
        player.stop()
        self.assertTrue(process.terminated)
        self.assertEqual(player.status(), PlaybackStatus("stopped"))

    @unittest.skipUnless(hasattr(socket, 'AF_UNIX'), 'MPV IPC uses Unix-domain sockets')
    def test_ipc_ignores_event_and_reads_fragmented_matching_response(self):
        player, _process, _ = self.make_player()
        player._socket_path = "/private/mpv.sock"
        player._ipc = MPVPlayer._ipc.__get__(player, MPVPlayer)
        with patch("tvformic.mpv.socket.socket", FakeIPCSocket):
            response = player._ipc({"command": ["get_property", "pause"]})
        self.assertEqual(response["data"], 42)
        self.assertEqual(FakeIPCSocket.sent_request["command"], ["get_property", "pause"])
        self.assertIn("request_id", FakeIPCSocket.sent_request)

    def test_process_termination_races_do_not_break_cleanup(self):
        player, process, _ = self.make_player()

        def timeout(*, timeout=None):
            raise subprocess.TimeoutExpired("mpv", timeout)

        process.wait = timeout
        process.terminate = lambda: (_ for _ in ()).throw(ProcessLookupError())
        process.kill = lambda: (_ for _ in ()).throw(ProcessLookupError())
        player.play({"engine": "hls", "url": "https://example.test/stream"})
        player.stop()
        self.assertIsNone(player._process)
        self.assertEqual(player.status(), PlaybackStatus("stopped"))

    def test_failure_logs_are_actionable_and_do_not_include_source(self):
        with self.assertLogs("tvformic.mpv", level="WARNING") as captured:
            with patch("tvformic.mpv.shutil.which", return_value=None):
                player = MPVPlayer()
                player.play({"engine": "hls", "url": "https://example.test/?token=private"})
        logged = " ".join(captured.output)
        self.assertIn("install mpv", logged)
        self.assertNotIn("private", logged)

        with self.assertLogs("tvformic.mpv", level="WARNING") as captured:
            player, process, _ = self.make_player()
            player.play({"engine": "hls", "url": "https://example.test/?token=private"})
            process.returncode = 17
            player.status()
        logged = " ".join(captured.output)
        self.assertIn("17", logged)
        self.assertNotIn("private", logged)

    @unittest.skipUnless(hasattr(socket, 'AF_UNIX'), 'MPV IPC uses Unix-domain sockets')
    def test_fragmented_input_client_message_dispatches_on_callback_worker(self):
        player, _process, _captured = self.make_player()
        player.play({"engine": "hls", "url": "https://example.test/stream"})
        seen = []
        done = threading.Event()

        def callback(action):
            seen.append((action, threading.current_thread().name))
            done.set()

        player.set_action_handler(callback)
        actions = queue.Queue()
        stop_event = threading.Event()
        worker = threading.Thread(
            target=player._dispatch_actions,
            args=(actions, stop_event, callback),
            name="test-action-worker",
            daemon=True,
        )
        worker.start()
        with patch("tvformic.mpv.socket.socket", FakeEventSocket):
            player._read_events("/private/mpv.sock", actions, stop_event)
        self.assertTrue(done.wait(1))
        self.assertEqual(seen, [("channel_up", "test-action-worker")])
        stop_event.set()
        actions.put(None)
        worker.join(timeout=1)

    def test_running_worker_keeps_callback_captured_for_its_run(self):
        player, _process, _captured = self.make_player()
        first_calls = []
        second_calls = []
        called = threading.Event()

        def first_callback(action):
            first_calls.append(action)
            called.set()

        player.set_action_handler(first_callback)
        actions = queue.Queue()
        stopped = threading.Event()
        worker = threading.Thread(
            target=player._dispatch_actions,
            args=(actions, stopped, player._action_handler),
            daemon=True,
        )
        worker.start()
        player.set_action_handler(second_calls.append)
        actions.put("menu")
        self.assertTrue(called.wait(1))
        self.assertEqual(first_calls, ["menu"])
        self.assertEqual(second_calls, [])
        stopped.set()
        actions.put(None)
        worker.join(timeout=1)

    def test_stop_event_rejects_stale_event_for_next_run(self):
        player, _process, _captured = self.make_player()
        player.play({"engine": "hls", "url": "https://example.test/stream"})
        seen = []
        player.set_action_handler(seen.append)
        actions = queue.Queue()
        stopped = threading.Event()
        stopped.set()
        with patch("tvformic.mpv.socket.socket", FakeEventSocket):
            player._read_events("/private/mpv.sock", actions, stopped)
        self.assertTrue(actions.empty())
        self.assertEqual(seen, [])


if __name__ == "__main__":
    unittest.main()
