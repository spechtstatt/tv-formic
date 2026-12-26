import unittest
from tvformic.playback import SimulatedPlayer


class SimulatedPlaybackTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.player = SimulatedPlayer(clock=lambda: self.now, delay=1)

    def test_play_loads_then_plays_and_stop_resets(self):
        self.player.play({'type': 'browser'})
        self.assertEqual(self.player.status().state, 'loading')
        self.now += 1
        self.assertEqual(self.player.status().state, 'playing')
        self.player.stop()
        self.assertEqual(self.player.status().state, 'stopped')

    def test_failure_is_recoverable_without_network(self):
        self.player.play({'simulate': 'unavailable'})
        self.now += 1
        self.assertEqual(self.player.status().state, 'unavailable')
        self.player.retry()
        self.assertEqual(self.player.status().state, 'loading')
        self.now += 1
        self.assertEqual(self.player.status().state, 'unavailable')
