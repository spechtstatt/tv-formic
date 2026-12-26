import unittest
from tvformic.playback import PlaybackStatus
from tvformic.routing import DirectPlayerRouter
from tvformic.controller import Controller
from types import SimpleNamespace


class FakeMpv:
    def __init__(self):
        self.started = []
        self.stops = 0
        self.retries = 0

    def play(self, source): self.started.append(source)
    def stop(self): self.stops += 1
    def status(self): return PlaybackStatus('playing')
    def retry(self): self.retries += 1
    def set_action_handler(self, handler): self.handler = handler


class DirectPlayerRouterTests(unittest.TestCase):
    def test_selects_mpv_and_stops_before_unsupported_browser(self):
        mpv = FakeMpv()
        router = DirectPlayerRouter(mpv)
        router.play({'engine': 'mpv', 'url': 'https://example.test/live'})
        self.assertEqual(router.status().state, 'playing')
        router.play({'engine': 'browser', 'url': 'https://example.test'})
        self.assertEqual(mpv.stops, 1)
        self.assertEqual(router.status().state, 'unsupported')
        self.assertEqual(router.status().error, 'unsupported_source')
        router.retry()
        self.assertEqual(router.status().state, 'unsupported')
        self.assertEqual(len(mpv.started), 1)

    def test_controller_treats_unsupported_source_as_temporary_unavailability(self):
        router = DirectPlayerRouter(FakeMpv())
        config = SimpleNamespace(language='fr', channels=[SimpleNamespace(
            id='orf1', name='ORF 1', icon=None,
            source={'engine': 'browser', 'url': 'https://example.test'})])
        controller = Controller(config, router, mode='direct')
        state = controller.action('confirm')
        self.assertEqual(state['mode'], 'direct')
        self.assertEqual(state['playback_state'], 'unavailable')
        self.assertEqual(state['channels'][0]['status'], 'unavailable')
        self.assertEqual(controller.action('home')['view'], 'menu')

    def test_mpv_keyboard_action_reaches_shared_controller(self):
        mpv = FakeMpv()
        router = DirectPlayerRouter(mpv)
        config = SimpleNamespace(language='fr', channels=[SimpleNamespace(
            id='direct', name='Direct', icon=None,
            source={'engine': 'mpv', 'url': 'https://example.test/stream'})])
        controller = Controller(config, router, mode='direct')
        router.set_action_handler(controller.player_action)
        controller.action('confirm')
        self.assertEqual(controller.snapshot()['view'], 'playing')
        mpv.handler('home')
        state = controller.snapshot()
        self.assertEqual(state['view'], 'menu')
        self.assertEqual(state['channels'][0]['status'], 'available')
        self.assertEqual(mpv.stops, 1)

    def test_routes_retry_and_action_handler(self):
        mpv = FakeMpv()
        router = DirectPlayerRouter(mpv)
        seen = []
        router.set_action_handler(lambda action, token: seen.append((action, token)))
        router.play({'engine': 'mpv', 'url': 'https://example.test/live'})
        first_handler = mpv.handler
        first_handler('home')
        self.assertEqual(seen[0][0], 'home')
        router.retry()
        self.assertEqual(len(mpv.started), 2)
        self.assertFalse(router.is_current_event(seen[0][1]))
        self.assertEqual(mpv.stops, 1)

    def test_old_queued_key_does_not_affect_new_player(self):
        mpv = FakeMpv()
        router = DirectPlayerRouter(mpv)
        config = SimpleNamespace(language='fr', channels=[
            SimpleNamespace(id='a', name='A', icon=None, source={'engine': 'mpv', 'url': 'https://example.test/a'}),
            SimpleNamespace(id='b', name='B', icon=None, source={'engine': 'mpv', 'url': 'https://example.test/b'}),
        ])
        controller = Controller(config, router, mode='direct')
        router.set_action_handler(controller.player_action)
        controller.action('confirm')
        old_handler = mpv.handler
        controller.action('channel_up')
        self.assertEqual(controller.snapshot()['selected_index'], 1)
        old_handler('home')
        self.assertEqual(controller.snapshot()['view'], 'playing')
        mpv.handler('home')
        self.assertEqual(controller.snapshot()['view'], 'menu')
