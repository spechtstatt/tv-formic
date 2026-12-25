"""Process-level checks for direct-mode shutdown behavior."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request


PROJECT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(
    sys.platform.startswith("linux") and Path("/proc/self/stat").exists(),
    "requires Linux procfs for safe child-process identity checks",
)
class DirectModeShutdownTests(unittest.TestCase):
    def test_sigterm_stops_spawned_mpv(self):
        with tempfile.TemporaryDirectory(prefix="tvformic-shutdown-") as temp:
            temp_path = Path(temp)
            fake_bin = temp_path / "bin"
            fake_bin.mkdir()
            pid_file = temp_path / "mpv.pid"
            quit_file = temp_path / "mpv.quit"
            fake_mpv = fake_bin / "mpv"
            fake_mpv.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, socket, sys, time\n"
                "import threading\n"
                f"pid_file = {str(pid_file)!r}\n"
                f"quit_file = {str(quit_file)!r}\n"
                "path = next(arg.split('=', 1)[1] for arg in sys.argv if arg.startswith('--input-ipc-server='))\n"
                "with open(pid_file, 'w') as stream: stream.write(str(os.getpid()))\n"
                "server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)\n"
                "server.bind(path)\n"
                "server.listen()\n"
                "server.settimeout(0.1)\n"
                "running = threading.Event()\n"
                "running.set()\n"
                "def handle(client):\n"
                "    with client:\n"
                "        reader = client.makefile('rb')\n"
                "        while running.is_set():\n"
                "            line = reader.readline()\n"
                "            if not line: return\n"
                "            request = json.loads(line)\n"
                "            command = request.get('command', [])\n"
                "            if command == ['get_property', 'idle-active']:\n"
                "                answer = {'error': 'success', 'data': True}\n"
                "            elif command == ['quit']:\n"
                "                with open(quit_file, 'w') as stream: stream.write('quit')\n"
                "                answer = {'error': 'success'}\n"
                "                running.clear()\n"
                "            else:\n"
                "                answer = {'error': 'success'}\n"
                "            answer['request_id'] = request.get('request_id')\n"
                "            client.sendall(json.dumps(answer).encode() + b'\\n')\n"
                "            if command == ['quit']: return\n"
                "while running.is_set():\n"
                "    try: client, _ = server.accept()\n"
                "    except socket.timeout: continue\n"
                "    threading.Thread(target=handle, args=(client,), daemon=True).start()\n"
                "server.close()\n",
                encoding="utf-8",
            )
            fake_mpv.chmod(0o755)

            env = os.environ.copy()
            env["PATH"] = str(fake_bin) + os.pathsep + env.get("PATH", "")
            env["PYTHONPATH"] = str(PROJECT) + os.pathsep + env.get("PYTHONPATH", "")
            env["XDG_STATE_HOME"] = str(temp_path / "state")
            log_path = temp_path / "server.log"
            server = None
            child_pid = None
            child_start_time = None
            with log_path.open("w+") as log:
                try:
                    server = subprocess.Popen(
                        [sys.executable, "-m", "tvformic", "--mode", "direct", "--port", "0"],
                        cwd=PROJECT,
                        env=env,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                    )
                    deadline = time.monotonic() + 8
                    port = None
                    while time.monotonic() < deadline:
                        log.flush()
                        text = log_path.read_text(encoding="utf-8")
                        marker = "tv-formic direct: http://127.0.0.1:"
                        if marker in text:
                            port = int(text.split(marker, 1)[1].split("/", 1)[0])
                            break
                        if server.poll() is not None:
                            self.fail(f"dashboard exited during startup: {text}")
                        time.sleep(0.05)
                    self.assertIsNotNone(port, "dashboard did not report its local URL")

                    for _ in range(2):
                        request = urllib.request.Request(
                            f"http://127.0.0.1:{port}/api/action",
                            data=json.dumps({"action": "right"}).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(request, timeout=3) as response:
                            self.assertEqual(response.status, 200)
                    request = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/action",
                        data=json.dumps({"action": "confirm"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(request, timeout=3) as response:
                        self.assertEqual(response.status, 200)
                        confirmation_state = json.loads(response.read())

                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline and not pid_file.exists():
                        time.sleep(0.05)
                    self.assertTrue(
                        pid_file.exists(),
                        f"fake MPV was not started; state={confirmation_state!r}; log={log_path.read_text(encoding='utf-8')!r}",
                    )
                    child_pid = int(pid_file.read_text(encoding="utf-8"))
                    child_start_time = self._proc_start_time(child_pid)

                    server.send_signal(signal.SIGTERM)
                    server.wait(timeout=5)
                    deadline = time.monotonic() + 3
                    while time.monotonic() < deadline and not quit_file.exists():
                        time.sleep(0.05)
                    self.assertTrue(quit_file.exists(), "server SIGTERM did not send MPV its quit command")
                finally:
                    if server is not None and server.poll() is None:
                        server.kill()
                        server.wait(timeout=3)
                    if child_pid is None and pid_file.exists():
                        try:
                            child_pid = int(pid_file.read_text(encoding="utf-8"))
                            child_start_time = self._proc_start_time(child_pid)
                        except (OSError, ValueError):
                            child_pid = None
                    if (child_pid is not None and child_start_time is not None
                            and self._proc_start_time(child_pid) == child_start_time):
                        try:
                            os.kill(child_pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass

    @staticmethod
    def _proc_start_time(pid):
        """Return Linux procfs start ticks, preventing cleanup of a reused PID."""
        try:
            fields = Path(f"/proc/{pid}/stat").read_text(encoding="ascii").split()
            return fields[21]
        except (OSError, IndexError):
            return None


if __name__ == "__main__":
    unittest.main()
