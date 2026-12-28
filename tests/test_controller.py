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
        self.controller = Controller(SimpleNamespace(language='fr', channels=self.channels),
                                     self.player, clock=lambda: self.now,
                                     wall_clock=lambda: 1000 + self.now, retry_limit=0)

    def test_select_switch_and_return_home(self):
        self.assertEqual(self.controller.snapshot()['channels'][0]['status'], 'available')
        state = self.controller.action('confirm')
        self.assertEqual((state['view'], state['channels'][0]['status']), ('playing', 'loading'))
        self.now = 2
        self.assertEqual(self.controller.snapshot()['channels'][0]['status'], 'available')
        self.assertEqual(self.controller.action('up')['selected_index'], 0)
        state = self.controller.action('channel_up')
        self.assertEqual((state['selected_index'], state['channels'][1]['status']), (1, 'loading'))
        self.now = 4
        self.assertEqual(self.controller.snapshot()['channels'][1]['status'], 'unavailable')
        self.now = 8
        state = self.controller.snapshot()
        self.assertEqual(state['view'], 'menu')
        self.assertEqual(state['channels'][1]['status'], 'unavailable')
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

    def test_number_selection_from_menu_playback_and_unknown_number(self):
        channels = [SimpleNamespace(id='a', name='A', icon=None, number=1, source={}),
                    SimpleNamespace(id='b', name='B', icon=None, number=2, source={})]
        controller = Controller(SimpleNamespace(language='fr', channels=channels), self.player)
        state = controller.action('digit_2')
        self.assertEqual((state['selected_index'], state['view']), (1, 'playing'))
        state = controller.action('digit_9')
        self.assertEqual((state['selected_index'], state['view']), (1, 'playing'))
        state = controller.action('digit_1')
        self.assertEqual((state['selected_index'], state['view']), (0, 'playing'))
        controller.shutdown()

    def test_multi_digit_numbers_and_cancelled_prefix(self):
        channels = [SimpleNamespace(id='a', name='A', icon=None, number=1, source={}),
                    SimpleNamespace(id='b', name='B', icon=None, number=12, source={})]
        controller = Controller(SimpleNamespace(language='fr', channels=channels), self.player)
        state = controller.action('digit_1')
        self.assertEqual(state['view'], 'menu')
        state = controller.action('digit_2')
        self.assertEqual((state['selected_index'], state['view']), (1, 'playing'))
        controller.action('home')
        controller.action('digit_1')
        generation = controller._number_generation
        controller._number_timeout('1', generation)
        self.assertEqual((controller.snapshot()['selected_index'], controller.snapshot()['view']), (0, 'playing'))
        controller.action('home')
        controller.action('digit_1')
        generation = controller._number_generation
        controller.action('home')
        controller._number_timeout('1', generation)
        self.assertEqual(controller.snapshot()['view'], 'menu')
        controller.shutdown()

    def test_unavailable_state_expires_to_presumed_available(self):
        controller = Controller(SimpleNamespace(language='fr', channels=self.channels),
                                self.player, clock=lambda: self.now,
                                wall_clock=lambda: 1000 + self.now, status_ttl=5,
                                failure_notice_seconds=1, retry_limit=0)
        controller.action('right')
        controller.action('confirm')
        self.now = 2
        failed = controller.snapshot()['channels'][1]
        self.assertEqual(failed['status'], 'unavailable')
        self.now = 8
        expired = controller.snapshot()['channels'][1]
        self.assertEqual(expired['status'], 'available')
        self.assertIsNone(expired['status_checked_at'])

    def test_third_separate_failure_escalates_and_needs_explicit_cli_retry(self):
        failing = SimpleNamespace(id='fail', name='Fail', icon=None,
                                  source={'simulate': 'unavailable'})
        now = [0.0]
        player = SimulatedPlayer(clock=lambda: now[0], delay=0)
        controller = Controller(SimpleNamespace(language='fr', channels=[failing]), player,
                                clock=lambda: now[0], wall_clock=lambda: now[0],
                                status_ttl=1, failure_notice_seconds=0, retry_limit=0)
        for attempt in range(3):
            if attempt:
                now[0] += 2
                controller.snapshot()
            controller.retry_channel('fail')
            state = controller.snapshot()['channels'][0]
            if attempt < 2:
                now[0] += 1
                controller.snapshot()
        self.assertEqual(state['failure_count'], 3)
        self.assertTrue(state['needs_attention'])
        self.assertEqual(state['status'], 'unavailable')
        controller.action('home')
        controller.action('confirm')
        self.assertEqual(controller.snapshot()['view'], 'menu')

    def test_explicit_provider_login_stays_visible_until_operator_recovers(self):
        class LoginPlayer:
            def __init__(self):
                self.opened = []
                self.recovered = 0
            def play(self, _source): pass
            def status(self): return SimpleNamespace(state='stopped', error=None)
            def stop(self): pass
            def open_provider_login(self, provider): self.opened.append(provider)
            def return_to_dashboard(self): self.recovered += 1

        player = LoginPlayer()
        controller = Controller(SimpleNamespace(language='fr', channels=self.channels), player)
        state = controller.provider_login('magenta')
        self.assertEqual(player.opened, ['magenta'])
        self.assertTrue(state['provider_login_active'])
        self.assertEqual(state['playback_state'], 'manual')
        self.assertTrue(controller.snapshot()['provider_login_active'])
        recovered = controller.playback_recover()
        self.assertFalse(recovered['provider_login_active'])
        self.assertEqual(player.recovered, 1)

    def test_browser_manual_play_prompt_returns_to_dashboard_without_confirmation(self):
        class BrowserManualPlayer:
            def __init__(self): self.current = 'stopped'; self.stops = 0
            def play(self, _source): self.current = 'manual'
            def status(self): return SimpleNamespace(state=self.current, error='play_action_required')
            def retry(self): self.current = 'manual'
            def stop(self): self.current = 'stopped'; self.stops += 1

        now = [0.0]
        channel = SimpleNamespace(id='browser', name='Browser', icon=None,
                                  source={'engine': 'browser'})
        player = BrowserManualPlayer()
        controller = Controller(SimpleNamespace(language='fr', channels=[channel]), player,
                                clock=lambda: now[0], retry_limit=2,
                                failure_notice_seconds=4)
        state = controller.action('confirm')
        self.assertEqual(state['playback_state'], 'unavailable')
        self.assertEqual(state['channels'][0]['status'], 'unavailable')
        now[0] = 4
        state = controller.snapshot()
        self.assertEqual(state['view'], 'menu')
        self.assertEqual(state['channels'][0]['status'], 'unavailable')
        self.assertEqual(player.stops, 2)

    def test_retry_uses_bounded_exponential_backoff_and_home_stops(self):
        class AlwaysFailPlayer:
            def __init__(self):
                self.retries = 0
                self.current = 'stopped'
                self.stops = 0
            def play(self, _source): self.current = 'unavailable'
            def stop(self):
                self.stops += 1
                self.current = 'stopped'
            def status(self): return SimpleNamespace(state=self.current, error='timeout')
            def retry(self): self.retries += 1

        now = [0.0]
        player = AlwaysFailPlayer()
        controller = Controller(SimpleNamespace(language='fr', channels=self.channels), player,
                                clock=lambda: now[0], retry_limit=2, retry_base=1)
        controller.action('confirm')
        self.assertEqual(controller.snapshot()['playback_state'], 'loading')
        now[0] = 1
        controller.snapshot()
        self.assertEqual(player.retries, 1)
        now[0] = 2.99
        controller.snapshot()
        self.assertEqual(player.retries, 1)
        now[0] = 3.0
        controller.snapshot()
        self.assertEqual(player.retries, 2)
        now[0] = 10
        state = controller.snapshot()
        self.assertEqual(player.retries, 2)
        self.assertEqual(state['view'], 'menu')
        self.assertEqual(state['channels'][0]['status'], 'unavailable')
        self.assertEqual(controller.action('home')['view'], 'menu')
        self.assertEqual(player.current, 'stopped')
        self.assertGreaterEqual(player.stops, 1)
