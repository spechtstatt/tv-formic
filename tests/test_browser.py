import unittest

from tvformic.browser import BrowserControlError, FirefoxPlayer
from tvformic.controller import Controller
from tvformic.playback import PlaybackStatus
from tvformic.routing import DirectPlayerRouter


class FakeFirefoxSession:
    def __init__(self):
        self.urls = []
        self.videos = []
        self.closed_tabs = 0
        self.closed = False
        self.dashboard_focused = 0
        self.focus_result = True
        self.keys_sent = []
        self.presented = 0

    def connect(self): pass
    def open_stream(self, url): self.urls.append(url)
    def inspect_video(self, provider_observer=None): return self.videos
    def focus_player(self, max_tabs): return self.focus_result
    def send_key(self, key): self.keys_sent.append(key)
    def present_stream(self): self.presented += 1
    def close_stream(self, *, show_dashboard=True):
        self.closed_tabs += 1
        self.dashboard_focused += 1
    def close(self): self.closed = True


class FakeKeys:
    def __init__(self):
        self.callback = None
        self.starts = 0
        self.stops = 0
    def start(self, callback):
        self.callback = callback
        self.starts += 1
    def stop(self): self.stops += 1
    def press(self, action): self.callback(action)


class BrowserPlayerTests(unittest.TestCase):
    def setUp(self):
        self.now = [0.0]
        self.session = FakeFirefoxSession()
        self.keys = FakeKeys()
        self.player = FirefoxPlayer(dashboard_url='http://127.0.0.1:8765/',
                                    session_factory=lambda: self.session,
                                    key_listener=self.keys,
                                    clock=lambda: self.now[0],
                                    startup_timeout=10, progress_timeout=4)

    def test_orf_autoplay_prompt_sends_space_and_fullscreen_keys_then_verifies_video(self):
        source = {'engine': 'browser', 'url': 'https://on.orf.at/live?channel=orf1',
                  'browser_policy': 'orf'}
        self.player.play(source)
        self.assertEqual(self.session.urls, [source['url']])
        self.assertEqual(self.player.status(), PlaybackStatus('loading'))
        self.session.videos = {'videos': [{'readyState': 0, 'paused': True,
                                           'error': False, 'currentTime': 0}],
                               'autoplayPrompt': True}
        self.assertEqual(self.player.status(), PlaybackStatus('loading'))
        self.assertEqual(self.session.keys_sent, ['f', 'Space'])
        self.assertEqual(self.session.presented, 0)
        self.session.videos = [{'readyState': 3, 'paused': False, 'error': False,
                                'currentTime': 2.0}]
        self.assertEqual(self.player.status(), PlaybackStatus('loading'))
        self.session.videos = {'videos': [{'readyState': 3, 'paused': False, 'error': False,
                                           'currentTime': 3.0}], 'fullscreen': True}
        self.assertEqual(self.player.status(), PlaybackStatus('playing'))
        self.assertEqual(self.session.presented, 1)
        self.session.videos['videos'][0]['currentTime'] = 4.0
        self.assertEqual(self.player.status(), PlaybackStatus('playing'))
        self.assertEqual(self.session.presented, 1)
        self.session.videos = [{'readyState': 4, 'paused': True, 'error': False,
                                'currentTime': 3.0}]
        self.assertEqual(self.player.status(), PlaybackStatus('manual', 'play_action_required'))
        self.session.videos[0]['error'] = True
        self.assertEqual(self.player.status(), PlaybackStatus('unavailable', 'browser_media_error'))

    def test_orf_unfocused_player_fails_without_sending_play_keys(self):
        self.player.play({'engine': 'browser', 'url': 'https://on.orf.at/live?channel=orf2',
                          'browser_policy': 'orf'})
        self.session.videos = {'videos': [{'readyState': 1, 'paused': True,
                                           'error': False, 'currentTime': 0}],
                               'autoplayPrompt': True}
        self.session.focus_result = False
        self.assertEqual(self.player.status(),
                         PlaybackStatus('unavailable', 'player_focus_failed'))
        self.assertEqual(self.session.keys_sent, [])

    def test_home_key_handler_is_removed_with_owned_provider_tab(self):
        seen = []
        self.player.set_action_handler(seen.append)
        self.player.play({'engine': 'browser', 'url': 'https://on.orf.at/live?channel=orf1'})
        self.keys.press('home')
        self.assertEqual(seen, ['home'])
        self.player.stop()
        self.assertEqual(self.session.closed_tabs, 1)
        self.assertEqual(self.session.dashboard_focused, 1)
        self.assertGreaterEqual(self.keys.stops, 1)
        self.assertFalse(self.session.closed)
        self.player.shutdown()
        self.assertTrue(self.session.closed)

    def test_missing_browser_control_is_explicit_and_does_not_claim_playing(self):
        def broken_session():
            raise BrowserControlError('no Marionette endpoint')
        player = FirefoxPlayer(dashboard_url='http://127.0.0.1:8765/',
                               session_factory=broken_session, key_listener=FakeKeys())
        player.play({'engine': 'browser', 'url': 'https://on.orf.at/live?channel=orf1'})
        self.assertEqual(player.status(), PlaybackStatus('unsupported', 'browser_control_unavailable'))

    def test_explicit_provider_login_presents_only_approved_magenta_page(self):
        status = self.player.open_provider_login('magenta', 'https://tv.magenta.at/')
        self.assertEqual(status, PlaybackStatus('manual', 'explicit_provider_login'))
        self.assertEqual(self.session.urls, ['https://tv.magenta.at/'])
        self.assertEqual(self.session.presented, 1)
        self.assertEqual(self.player.status(), status)
        self.player.return_to_dashboard()
        self.assertEqual(self.session.dashboard_focused, 1)
        with self.assertRaises(BrowserControlError):
            self.player.open_provider_login('magenta', 'https://example.invalid/login')

    def test_router_switches_engines_and_rejects_stale_browser_actions(self):
        class FakePlayer:
            def __init__(self):
                self.status_value = PlaybackStatus('stopped')
                self.handler = None
                self.stops = 0
            def set_action_handler(self, handler): self.handler = handler
            def play(self, _source): self.status_value = PlaybackStatus('playing')
            def status(self): return self.status_value
            def stop(self):
                self.stops += 1
                self.status_value = PlaybackStatus('stopped')
            def retry(self): self.status_value = PlaybackStatus('loading')

        mpv, browser = FakePlayer(), FakePlayer()
        router = DirectPlayerRouter(mpv, browser)
        seen = []
        router.set_action_handler(lambda action, token: seen.append((action, token)))
        router.play({'engine': 'browser', 'url': 'https://on.orf.at/live?channel=orf1'})
        old_handler = browser.handler
        router.play({'engine': 'mpv', 'url': 'https://stream.example/live.m3u8'})
        old_handler('home')
        self.assertEqual(seen, [])
        self.assertEqual(browser.stops, 1)
        self.assertEqual(router.status(), PlaybackStatus('playing'))
        self.assertEqual(router._active_player, mpv)

    def test_browser_failure_returns_to_dashboard_without_retrying_or_replaying_ads(self):
        class FailingBrowser:
            def __init__(self): self.retries = 0
            def play(self, _source): pass
            def stop(self): pass
            def status(self): return PlaybackStatus('unavailable', 'browser_media_error')
            def retry(self): self.retries += 1

        now = [0.0]
        browser = FailingBrowser()
        channels = [type('Channel', (), {
            'id': 'orf1', 'name': 'ORF 1', 'icon': None,
            'source': {'engine': 'browser', 'url': 'https://on.orf.at/live?channel=orf1'}
        })()]
        controller = Controller(type('Config', (), {'language': 'fr', 'channels': channels})(),
                                browser, mode='direct', clock=lambda: now[0],
                                failure_notice_seconds=4)
        controller.action('confirm')
        now[0] = 60
        state = controller.snapshot()
        self.assertEqual(state['view'], 'menu')
        self.assertEqual(state['channels'][0]['status'], 'unavailable')
        self.assertEqual(browser.retries, 0)


if __name__ == '__main__':
    unittest.main()
