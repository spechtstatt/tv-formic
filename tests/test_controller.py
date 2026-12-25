import unittest
from types import SimpleNamespace
from tvformic.controller import Controller
from tvformic.playback import SimulatedPlayer


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.player = SimulatedPlayer(clock=lambda: self.now, delay=1)
        self.channels = [SimpleNamespace(id='a', name='A', icon=None, source={}),
                         SimpleNamespace(id='b', name='B', icon=None,
                                         source={'simulate': 'unavailable'})]
        self.controller = Controller(SimpleNamespace(language='fr', channels=self.channels), self.player)

    def test_select_switch_and_return_home(self):
        self.assertEqual(self.controller.snapshot()['channels'][0]['status'], 'unknown')
        state = self.controller.action('confirm')
        self.assertEqual((state['view'], state['channels'][0]['status']), ('playing', 'loading'))
        self.now = 2
        self.assertEqual(self.controller.snapshot()['channels'][0]['status'], 'available')
        self.assertEqual(self.controller.action('up')['selected_index'], 0)
        state = self.controller.action('channel_up')
        self.assertEqual((state['selected_index'], state['channels'][1]['status']), (1, 'loading'))
        self.now = 4
        self.assertEqual(self.controller.snapshot()['channels'][1]['status'], 'unavailable')
        self.assertEqual(self.controller.action('confirm')['channels'][1]['status'], 'loading')
        state = self.controller.action('home')
        self.assertEqual(state['view'], 'menu')
        self.assertEqual(self.player.status().state, 'stopped')
        self.assertEqual(state['playback_state'], 'stopped')

    def test_grid_navigation_moves_between_visual_rows(self):
        channels = self.channels + [SimpleNamespace(id='c', name='C', icon=None, source={}),
                                    SimpleNamespace(id='d', name='D', icon=None, source={})]
        controller = Controller(SimpleNamespace(language='fr', channels=channels), self.player)
        self.assertEqual(controller.action('down', columns=3)['selected_index'], 3)
        self.assertEqual(controller.action('up', columns=3)['selected_index'], 0)
        self.assertEqual(controller.action('right', columns=3)['selected_index'], 1)

    def test_navigation_wraps_and_invalid_action_is_rejected(self):
        self.assertEqual(self.controller.action('up')['selected_index'], 1)
        self.assertEqual(self.controller.action('down')['selected_index'], 0)
        with self.assertRaises(ValueError):
            self.controller.action('not-an-action')
