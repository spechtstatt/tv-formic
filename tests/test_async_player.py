import threading
import time
import unittest
from tvformic.async_player import AsyncPlayer
from tvformic.playback import PlaybackStatus


class SlowPlayer:
    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.stopped = threading.Event()
        self.handler = None
    def set_action_handler(self, handler): self.handler = handler
    def is_current_event(self, token): return True
    def play(self, source):
        self.entered.set()
        self.release.wait(3)
    def status(self): return PlaybackStatus('playing')
    def stop(self): self.stopped.set()
    def shutdown(self): self.stopped.set()


class AsyncPlayerTests(unittest.TestCase):
    def test_slow_start_does_not_block_status_or_cancel(self):
        raw = SlowPlayer()
        player = AsyncPlayer(raw, poll_interval=0.01)
        try:
            player.play({'engine': 'browser'})
            self.assertTrue(raw.entered.wait(1))
            start = time.monotonic()
            self.assertEqual(player.status().state, 'loading')
            player.stop()
            self.assertEqual(player.status().state, 'stopped')
            self.assertLess(time.monotonic() - start, 0.2)
            raw.release.set()
            self.assertTrue(raw.stopped.wait(1))
            self.assertEqual(player.status().state, 'stopped')
        finally:
            raw.release.set()
            player.shutdown()

    def test_old_player_key_is_ignored_after_cancellation(self):
        raw = SlowPlayer()
        player = AsyncPlayer(raw, poll_interval=0.01)
        seen = []
        player.set_action_handler(lambda action, token: seen.append((action, token)))
        try:
            player.play({'engine': 'browser'})
            self.assertTrue(raw.entered.wait(1))
            raw.handler('home', 1)
            self.assertEqual(len(seen), 1)
            player.stop()
            raw.handler('home', 1)
            self.assertEqual(len(seen), 1)
            self.assertFalse(player.is_current_event(seen[0][1]))
        finally:
            raw.release.set()
            player.shutdown()
