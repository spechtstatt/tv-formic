"""Firefox/ORF adapter using a local geckodriver Marionette session.

Firefox remains responsible for the official page, login, Widevine and playback
policy. This adapter opens/closes provider tabs, observes HTML video state, and
uses the official ORF player's keyboard controls to start and fullscreen playback.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import select
import shutil
import socket
import subprocess
import threading
import time
from urllib.error import URLError, HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .playback import PlaybackStatus
from .browser_policies import GenericBrowserPolicy, default_browser_policies
from .virtual_display import VirtualDisplay

_LOG = logging.getLogger(__name__)


class BrowserControlError(RuntimeError):
    """Firefox automation is unavailable or the dashboard tab is missing."""


class FirefoxSession:
    """Small WebDriver client for a Firefox started by the television session."""

    def __init__(self, *, dashboard_url, marionette_port=2828, timeout=15.0,
                 executable=None, popen=subprocess.Popen, opener=urlopen):
        self.dashboard_url = dashboard_url
        self.marionette_port = int(marionette_port)
        self.timeout = timeout
        self.executable = executable or shutil.which('geckodriver')
        self._popen = popen
        self._opener = opener
        self._process = None
        self._base_url = None
        self.session_id = None
        self.dashboard_handle = None
        self.stream_handle = None
        self._virtual_display = VirtualDisplay()
        self._stage_geometry = None
        self._lock = threading.RLock()

    def _request(self, method, path, body=None):
        if self._base_url is None:
            raise BrowserControlError('Firefox remote control is not connected')
        data = None if body is None else json.dumps(body).encode('utf-8')
        request = Request(self._base_url + path, data=data, method=method,
                          headers={'Content-Type': 'application/json'})
        try:
            with self._opener(request, timeout=self.timeout) as response:
                payload = response.read(2_000_000)
        except HTTPError as exc:
            raise BrowserControlError(f'Firefox remote-control {method} {path.split("?")[0]} returned HTTP {exc.code}') from exc
        except (OSError, URLError, TimeoutError) as exc:
            raise BrowserControlError(f'Firefox remote-control {method} {path.split("?")[0]} failed ({type(exc).__name__})') from exc
        try:
            result = json.loads(payload or b'{}')
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise BrowserControlError('Firefox returned an invalid remote-control response') from exc
        if isinstance(result, dict) and 'sessionId' in result:
            return result
        value = result.get('value', result)
        if isinstance(value, dict) and value.get('error'):
            raise BrowserControlError('Firefox rejected a remote-control request')
        return value

    def connect(self):
        with self._lock:
            if self.session_id is not None:
                return
            if not self.executable:
                raise BrowserControlError('geckodriver is not installed')
            probe = socket.socket()
            try:
                probe.bind(('127.0.0.1', 0))
                port = probe.getsockname()[1]
            finally:
                probe.close()
            try:
                self._process = self._popen(
                    [self.executable, '--connect-existing', '--host', '127.0.0.1',
                     '--port', str(port), '--marionette-port', str(self.marionette_port)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError as exc:
                raise BrowserControlError('could not start geckodriver') from exc
            self._base_url = f'http://127.0.0.1:{port}'
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                if self._process.poll() is not None:
                    raise BrowserControlError('geckodriver could not attach to Firefox')
                try:
                    self._request('GET', '/status')
                    break
                except BrowserControlError:
                    time.sleep(0.05)
            else:
                self.close()
                raise BrowserControlError('Firefox remote control is not available')
            try:
                response = self._request('POST', '/session', {
                    'capabilities': {'alwaysMatch': {
                        'browserName': 'firefox', 'pageLoadStrategy': 'none'
                    }}
                })
                self.session_id = response.get('sessionId')
                if self.session_id is None and isinstance(response, dict):
                    self.session_id = response.get('sessionId')
                if not self.session_id:
                    raise BrowserControlError('geckodriver did not create a session')
                self._base_url += f'/session/{self.session_id}'
                self._find_dashboard_tab()
            except BrowserControlError:
                self.close()
                raise

    def _find_dashboard_tab(self):
        handles = self._request('GET', '/window/handles')
        wanted = urlsplit(self.dashboard_url)
        for handle in handles:
            self._request('POST', '/window', {'handle': handle})
            current = self._request('GET', '/url')
            actual = urlsplit(str(current))
            actual_path = actual.path.rstrip('/') or '/'
            wanted_path = wanted.path.rstrip('/') or '/'
            if (actual.scheme == wanted.scheme and actual.netloc == wanted.netloc and
                    actual_path == wanted_path):
                self.dashboard_handle = handle
                return
        raise BrowserControlError('open the tv-formic dashboard in the controlled Firefox window')

    def open_stream(self, url):
        self.connect()
        with self._lock:
            if self.stream_handle:
                self.close_stream()
            self.focus_dashboard()
            dashboard = self._request('GET', '/window/rect')
            self._stage_geometry = self._virtual_display.prepare(dashboard)
            self.staging = self._stage_geometry is not None
            result = self._request('POST', '/window/new', {'type': 'window' if self.staging else 'tab'})
            self.stream_handle = result.get('handle') if isinstance(result, dict) else None
            if not self.stream_handle:
                raise BrowserControlError('Firefox could not open a provider tab')
            self._request('POST', '/window', {'handle': self.stream_handle})
            if self.staging:
                self._request('POST', '/window/rect', self._stage_geometry[0])
            self._request('POST', '/url', {'url': url})

    def present_stream(self):
        if self.staging:
            with self._lock:
                self._request('POST', '/window', {'handle': self.stream_handle})
                self._request('POST', '/window/rect', self._stage_geometry[1])

    def inspect_video(self, provider_observer=None):
        if not self.stream_handle:
            raise BrowserControlError('provider tab is not open')
        with self._lock:
            self._request('POST', '/window', {'handle': self.stream_handle})
            observer = provider_observer or "return {};"
            result = self._request('POST', '/execute/sync', {
                'script': """
                    const state = {
                      videos: Array.from(document.querySelectorAll('video')).map(v => ({
                        readyState: v.readyState, paused: v.paused, ended: v.ended,
                        error: Boolean(v.error), currentTime: Number(v.currentTime) || 0
                      })),
                      fullscreen: Boolean(document.fullscreenElement ||
                        document.webkitFullscreenElement ||
                        Array.from(document.querySelectorAll('video')).some(v => {
                          const r = v.getBoundingClientRect();
                          return r.width >= window.innerWidth * 0.9 &&
                                 r.height >= window.innerHeight * 0.85;
                        })),
                    };
                    const provider = (() => { PROVIDER_OBSERVER })();
                    return Object.assign(state, provider && typeof provider === 'object' ? provider : {});
                """.replace('PROVIDER_OBSERVER', observer),
                'args': []
            })
            return result if isinstance(result, (dict, list)) else []

    def send_key(self, key):
        """Send a WebDriver keyboard action to the currently focused page control."""
        values = {'Space': '\uE00D', 'Tab': '\uE004'}
        value = values.get(key, key if len(key) == 1 else None)
        if value is None:
            raise ValueError('unsupported browser key')
        with self._lock:
            self._request('POST', '/actions', {'actions': [{
                'type': 'key', 'id': 'tvformic-provider-keyboard', 'actions': [
                    {'type': 'keyDown', 'value': value},
                    {'type': 'keyUp', 'value': value},
                ]
            }]})

    def focus_player(self, max_tabs=24):
        """Tab through visible controls until focus reaches the video surface."""
        if not self.stream_handle:
            raise BrowserControlError('provider tab is not open')
        with self._lock:
            self._request('POST', '/window', {'handle': self.stream_handle})
            for _ in range(max_tabs + 1):
                focused = self._request('POST', '/execute/sync', {'script': """
                    const v = Array.from(document.querySelectorAll('video')).find(x => {
                      const r = x.getBoundingClientRect();
                      return r.width > 0 && r.height > 0;
                    });
                    const a = document.activeElement;
                    return Boolean(v && a === v);
                """, 'args': []})
                if focused:
                    return True
                self.send_key('Tab')
            return False

    def focus_dashboard(self):
        if self.dashboard_handle:
            with self._lock:
                self._request('POST', '/window', {'handle': self.dashboard_handle})

    def close_stream(self):
        with self._lock:
            handle = self.stream_handle
            self.stream_handle = None
            if not handle or not self.session_id:
                return
            try:
                self._request('POST', '/window', {'handle': handle})
                self._request('DELETE', '/window')
            except BrowserControlError:
                pass
            try:
                self.focus_dashboard()
            except BrowserControlError:
                pass

    def close(self):
        """Stop only geckodriver; do not quit the user's Firefox session."""
        self.close_stream()
        self._virtual_display.close()
        process, self._process = self._process, None
        self.session_id = None
        self.dashboard_handle = None
        self._base_url = None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)


class _X11KeyEvent(ctypes.Structure):
    _fields_ = [('type', ctypes.c_int), ('serial', ctypes.c_ulong),
                ('send_event', ctypes.c_int), ('display', ctypes.c_void_p),
                ('window', ctypes.c_ulong), ('root', ctypes.c_ulong),
                ('subwindow', ctypes.c_ulong), ('time', ctypes.c_ulong),
                ('x', ctypes.c_int), ('y', ctypes.c_int),
                ('x_root', ctypes.c_int), ('y_root', ctypes.c_int),
                ('state', ctypes.c_uint), ('keycode', ctypes.c_uint),
                ('same_screen', ctypes.c_int)]


class _X11Event(ctypes.Union):
    _fields_ = [('type', ctypes.c_int), ('key', _X11KeyEvent),
                ('pad', ctypes.c_long * 24)]


class X11RemoteKeys:
    """Grab Home/back/menu/channel keys while Firefox owns the display."""

    _ACTIONS = {'Home': 'home', 'Escape': 'back', 'm': 'menu',
                'Page_Up': 'channel_up', 'Page_Down': 'channel_down',
                **{str(i): f'digit_{i}' for i in range(10)},
                **{f'KP_{i}': f'digit_{i}' for i in range(10)}}

    def __init__(self, display=None):
        self.display_name = display or os.environ.get('DISPLAY')
        self._thread = None
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._error = None
        self._callback = None

    def start(self, callback):
        if self._thread and self._thread.is_alive():
            if not self._stop.is_set():
                return
            self._thread.join(timeout=2)
            if self._thread.is_alive():
                raise BrowserControlError('previous remote-key capture did not stop')
        if not self.display_name:
            raise BrowserControlError('X11 display is required for local remote keys')
        self._stop.clear()
        self._ready.clear()
        self._error = None
        self._callback = callback
        self._thread = threading.Thread(target=self._run, name='tvformic-x11-keys', daemon=True)
        self._thread.start()
        if not self._ready.wait(2):
            self.stop()
            raise BrowserControlError('could not start local remote-key capture')
        if self._error:
            raise BrowserControlError('could not start local remote-key capture') from self._error

    def stop(self):
        self._stop.set()
        if self._thread and threading.current_thread() is not self._thread:
            self._thread.join(timeout=2)

    def request_stop(self):
        self._stop.set()

    def _run(self):
        x11 = ctypes.CDLL('libX11.so.6')
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XOpenDisplay.restype = ctypes.c_void_p
        display = x11.XOpenDisplay(self.display_name.encode())
        if not display:
            self._error = OSError('XOpenDisplay failed')
            self._ready.set()
            return
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
        x11.XStringToKeysym.restype = ctypes.c_ulong
        x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        x11.XKeysymToKeycode.restype = ctypes.c_ubyte
        x11.XGrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint,
                                 ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        x11.XUngrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint,
                                   ctypes.c_ulong]
        x11.XFlush.argtypes = [ctypes.c_void_p]
        x11.XConnectionNumber.argtypes = [ctypes.c_void_p]
        x11.XConnectionNumber.restype = ctypes.c_int
        x11.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.POINTER(_X11Event)]
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        root = x11.XDefaultRootWindow(display)
        grabs = []
        try:
            modifier_masks = (0, 2, 16, 18)  # none, CapsLock, NumLock, both
            for name in self._ACTIONS:
                keysym = x11.XStringToKeysym(name.encode())
                code = int(x11.XKeysymToKeycode(display, keysym))
                if code:
                    for modifiers in modifier_masks:
                        x11.XGrabKey(display, code, modifiers, root, 0, 1, 1)
                        grabs.append((code, modifiers))
            x11.XFlush(display)
            self._ready.set()
            connection = x11.XConnectionNumber(display)
            while not self._stop.is_set():
                ready, _, _ = select.select([connection], [], [], 0.25)
                if not ready:
                    continue
                event = _X11Event()
                x11.XNextEvent(display, ctypes.byref(event))
                if event.type != 2:
                    continue
                key_name = None
                for name in self._ACTIONS:
                    keysym = x11.XStringToKeysym(name.encode())
                    if int(x11.XKeysymToKeycode(display, keysym)) == event.key.keycode:
                        key_name = name
                        break
                if key_name and self._callback:
                    try:
                        self._callback(self._ACTIONS[key_name])
                    except Exception:
                        _LOG.exception('Remote-key action failed')
        except Exception as exc:
            self._error = exc
            self._ready.set()
        finally:
            for code, modifiers in grabs:
                x11.XUngrabKey(display, code, modifiers, root)
            x11.XFlush(display)
            x11.XCloseDisplay(display)


class FirefoxPlayer:
    """Open official browser sources beside the retained dashboard tab."""

    def __init__(self, *, dashboard_url, session_factory=None, key_listener=None,
                 clock=time.monotonic, startup_timeout=45.0,
                 progress_timeout=12.0, fullscreen_timeout=5.0,
                 max_focus_tabs=24, marionette_port=2828, policies=None):
        self.dashboard_url = dashboard_url
        self._session_factory = session_factory or (
            lambda: FirefoxSession(dashboard_url=dashboard_url,
                                   marionette_port=marionette_port))
        self._keys = key_listener or X11RemoteKeys()
        self._clock = clock
        self._startup_timeout = startup_timeout
        self._progress_timeout = progress_timeout
        self._fullscreen_timeout = fullscreen_timeout
        self._max_focus_tabs = max_focus_tabs
        self._policies = dict(default_browser_policies() if policies is None else policies)
        self._generic_policy = GenericBrowserPolicy()
        self._policy = self._generic_policy
        self._session = None
        self._source = None
        self._status = PlaybackStatus('stopped')
        self._started_at = 0.0
        self._last_progress = None
        self._last_progress_at = 0.0
        self._handler = None
        self._token = 0
        self._auto_start_attempted = False
        self._fullscreen_requested_at = None
        self._presented = False
        self._can_present = lambda: True

    def set_action_handler(self, handler):
        self._handler = handler

    def cancel_input(self):
        request = getattr(self._keys, 'request_stop', None)
        if request:
            request()

    def set_cancellation_check(self, checker):
        self._can_present = checker

    def play(self, source):
        url = source.get('url')
        if not isinstance(url, str) or urlsplit(url).scheme not in ('http', 'https'):
            self._status = PlaybackStatus('unavailable', 'invalid_source')
            return
        self.stop()
        self._source = dict(source)
        policy_name = self._source.get('browser_policy')
        self._policy = self._policies.get(policy_name, self._generic_policy)
        try:
            self._token += 1
            token = self._token
            self._status = PlaybackStatus('loading')
            def forward(action):
                if (token == self._token and self._handler is not None and
                        self._status.state in ('loading', 'playing', 'manual')):
                    self._handler(action)
            self._keys.start(forward)
            if self._session is None:
                self._session = self._session_factory()
                self._session.connect()
            self._session.open_stream(url)
            self._started_at = self._clock()
            self._last_progress = None
            self._last_progress_at = self._started_at
            self._auto_start_attempted = False
            self._fullscreen_requested_at = None
            self._presented = False
            self._status = PlaybackStatus('loading')
        except (BrowserControlError, OSError) as exc:
            _LOG.warning('Official browser playback could not start: %s', exc)
            self._close_stream()
            self._status = PlaybackStatus('unsupported', 'browser_control_unavailable')

    def _close_stream(self):
        try:
            self._keys.stop()
        except Exception:
            pass
        if self._session is not None:
            self._session.close_stream()

    def status(self):
        if self._status.state not in ('loading', 'playing', 'manual') or self._session is None:
            return self._status
        try:
            if self._policy is self._generic_policy:
                observation = self._session.inspect_video()
            else:
                observation = self._session.inspect_video(
                    provider_observer=self._policy.observation_script)
        except BrowserControlError:
            self._status = PlaybackStatus('unavailable', 'browser_unresponsive')
            return self._status
        if isinstance(observation, dict):
            videos = observation.get('videos', [])
            autoplay_prompt = bool(observation.get('autoplayPrompt'))
            fullscreen = bool(observation.get('fullscreen'))
        else:  # Keep compatibility with lightweight player adapters and tests.
            videos = observation
            autoplay_prompt = False
            fullscreen = False
        elapsed = self._clock() - self._started_at
        decision = self._policy.evaluate(observation if isinstance(observation, dict) else {})
        if decision is not None and decision.status is not None:
            self._status = decision.status
            return self._status
        if autoplay_prompt and not self._auto_start_attempted:
            self._auto_start_attempted = True
            try:
                self._policy.activate(self._session, self._max_focus_tabs)
                self._fullscreen_requested_at = self._clock()
            except (BrowserControlError, OSError, AttributeError, RuntimeError) as exc:
                error = str(exc) if str(exc) in ('player_focus_failed', 'player_control_failed') else 'player_control_failed'
                _LOG.warning('Could not activate provider browser controls: %s', type(exc).__name__)
                self._status = PlaybackStatus('unavailable', error)
                return self._status
        if not videos:
            if elapsed >= self._startup_timeout:
                self._status = PlaybackStatus('unknown', 'player_not_detected')
            else:
                self._status = PlaybackStatus('loading')
            return self._status
        if any(video.get('error') for video in videos):
            self._status = PlaybackStatus('unavailable', 'browser_media_error')
            return self._status
        if autoplay_prompt:
            if elapsed >= self._startup_timeout:
                self._status = PlaybackStatus('unavailable', 'autoplay_not_started')
            else:
                self._status = PlaybackStatus('loading')
            return self._status
        advancing = [float(video.get('currentTime') or 0) for video in videos
                     if not video.get('paused') and int(video.get('readyState') or 0) >= 2]
        if advancing:
            progress = max(advancing)
            if self._last_progress is None or progress > self._last_progress:
                self._last_progress = progress
                self._last_progress_at = self._clock()
            if self._clock() - self._last_progress_at < self._progress_timeout:
                if self._policy.can_present(fullscreen):
                    if not self._presented:
                        if not self._can_present():
                            return PlaybackStatus('stopped')
                        try:
                            self._session.present_stream()
                            self._presented = True
                        except (BrowserControlError, OSError):
                            self._status = PlaybackStatus('unavailable', 'presentation_failed')
                            return self._status
                    self._status = PlaybackStatus('playing')
                elif (self._fullscreen_requested_at is not None and
                      self._clock() - self._fullscreen_requested_at >= self._fullscreen_timeout):
                    self._status = PlaybackStatus('unavailable', 'fullscreen_failed')
                else:
                    self._status = PlaybackStatus('loading')
            elif elapsed >= self._startup_timeout:
                self._status = PlaybackStatus('unknown', 'video_not_advancing')
            else:
                self._status = PlaybackStatus('loading')
            return self._status
        if any(int(video.get('readyState') or 0) >= 2 and video.get('paused')
               for video in videos):
            self._status = PlaybackStatus('manual', 'play_action_required')
            return self._status
        if elapsed >= self._startup_timeout:
            self._status = PlaybackStatus('unknown', 'video_not_ready')
        else:
            self._status = PlaybackStatus('loading')
        return self._status

    def retry(self):
        if self._source is not None:
            self.play(self._source)

    def stop(self):
        self._token += 1
        self._close_stream()
        self._status = PlaybackStatus('stopped')

    def is_current_event(self, token):
        return (self._status.state in ('loading', 'playing', 'manual') and
                token == self._token)

    def shutdown(self):
        self.stop()
        if self._session is not None:
            self._session.close()
            self._session = None
