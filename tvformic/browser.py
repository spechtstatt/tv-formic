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
from .credentials import load_magenta
from .virtual_display import VirtualDisplay

_LOG = logging.getLogger(__name__)
MAGENTA_HOME_URL = 'https://tv.magenta.at/'
MAGENTA_FORM_SETTLE_SECONDS = 1.0
MAGENTA_CREDENTIAL_SETTLE_SECONDS = 5.0
MAGENTA_RESULT_SETTLE_SECONDS = 5.0


class BrowserControlError(RuntimeError):
    """Firefox automation is unavailable or the dashboard tab is missing."""


class MagentaSignInError(BrowserControlError):
    """A redacted, operator-safe Magenta sign-in failure detail."""

    def __init__(self, public_message):
        super().__init__('Magenta sign-in could not be completed')
        self.public_message = public_message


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
        self.magenta_stage = 'connecting to Firefox'
        self._lock = threading.RLock()

    def _request(self, method, path, body=None):
        if self._base_url is None:
            raise BrowserControlError('Firefox remote control is not connected')
        # WebDriver POST commands without parameters still require a JSON
        # object (for example element clear and click in geckodriver).
        if body is None and method == 'POST':
            body = {}
        data = None if body is None else json.dumps(body).encode('utf-8')
        request = Request(self._base_url + path, data=data, method=method,
                          headers={'Content-Type': 'application/json'})
        try:
            with self._opener(request, timeout=self.timeout) as response:
                payload = response.read(2_000_000)
        except HTTPError as exc:
            try:
                error = json.loads(exc.read(65536)).get('value', {}).get('error')
            except (ValueError, AttributeError, OSError):
                error = None
            allowed = {'stale element reference', 'element not interactable',
                       'element click intercepted', 'invalid element state',
                       'no such element', 'invalid argument', 'unknown error'}
            if error in allowed:
                raise BrowserControlError(f'Firefox WebDriver: {error}') from exc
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
            self._stage_geometry = self._virtual_display.prepare(dashboard, allow_create=False)
            self.staging = self._stage_geometry is not None
            if self.staging:
                # XRandR grows the root framebuffer for staging. Keep the
                # dashboard window at the physical output size so its loading
                # view does not briefly reflow across the combined desktop.
                try:
                    self._request('POST', '/window/rect', dashboard)
                except BrowserControlError:
                    _LOG.debug('Could not retain dashboard geometry while staging')
            result = self._request('POST', '/window/new', {'type': 'window' if self.staging else 'tab'})
            self.stream_handle = result.get('handle') if isinstance(result, dict) else None
            if not self.stream_handle:
                raise BrowserControlError('Firefox could not open a provider tab')
            self._request('POST', '/window', {'handle': self.stream_handle})
            if self.staging:
                self._request('POST', '/window/rect', self._stage_geometry[0])
            self._request('POST', '/url', {'url': url})

    def _activate_magenta_control(self, pattern):
        """Activate the exact labeled Magenta control through WebDriver."""
        element = self._request('POST', '/execute/sync', {
            'script': r"""
              const re = new RegExp(arguments[0], 'i');
              const visible = el => {
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0 &&
                  r.right > 0 && r.bottom > 0 &&
                  r.left < innerWidth && r.top < innerHeight && !el.disabled &&
                  getComputedStyle(el).visibility !== 'hidden' &&
                  getComputedStyle(el).display !== 'none';
              };
              const label = el => (el.innerText || el.getAttribute('aria-label') ||
                el.getAttribute('title') || '').replace(/\s+/g, ' ').trim();
              const semantic = Array.from(document.querySelectorAll(
                'button,a,[role="button"]'))
                .filter(el => visible(el) && label(el).length <= 120 && re.test(label(el)))
                .sort((a, b) => label(a).length - label(b).length);
              const custom = Array.from(document.querySelectorAll('[tabindex],[data-testid]'))
                .filter(el => visible(el) && label(el).length <= 120 && re.test(label(el)))
                .sort((a, b) => label(a).length - label(b).length);
              let el = semantic[0] || custom[0] || null;
              if (el) el.focus?.();
              return el;
            """, 'args': [pattern]
        })
        if element:
            try:
                self._request('POST', f"/element/{self._element_id(element)}/click")
                return True
            except BrowserControlError as exc:
                _LOG.debug('Magenta WebDriver control click failed: %s', type(exc).__name__)
        if self._magenta_control_has_focus(pattern):
            self.send_key('Enter')
            return True
        return False

    def _magenta_control_has_focus(self, pattern):
        return self._request('POST', '/execute/sync', {
            'script': r"""
              const el = document.activeElement;
              if (!el) return false;
              const r = el.getBoundingClientRect();
              const label = (el.innerText || el.getAttribute('aria-label') ||
                el.getAttribute('title') || '').replace(/\s+/g, ' ').trim();
              return r.width > 0 && r.height > 0 && label.length <= 120 &&
                new RegExp(arguments[0], 'i').test(label);
            """, 'args': [pattern]
        }) is True

    def _magenta_login_fields(self):
        return self._request('POST', '/execute/sync', {'script': r"""
          const visible = el => {
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 &&
              getComputedStyle(el).visibility !== 'hidden' &&
              getComputedStyle(el).display !== 'none';
          };
          const inputs = Array.from(document.querySelectorAll('input'))
            .filter(el => visible(el) && !el.disabled);
          const password = inputs.find(el => el.type === 'password');
          const form = password && (password.form || password.closest('form'));
          const scopedInputs = form ? inputs.filter(el => el.form === form) : inputs;
          const describe = el => [el.name, el.id, el.autocomplete,
            el.getAttribute('aria-label'), el.placeholder,
            ...(Array.from(el.labels || []).map(label => label.innerText))]
            .filter(Boolean).join(' ');
          const usernameCandidates = scopedInputs.filter(el => el !== password);
          const explicitUsername = usernameCandidates
            .filter(el => /username|user.?id|email|benutzername/i.test(describe(el)))
            .sort((a, b) => describe(b).length - describe(a).length);
          const username = explicitUsername[0] ||
            (usernameCandidates.length === 1 ? usernameCandidates[0] : null);
          const submitScope = form || (password && password.parentElement &&
            password.parentElement.parentElement) || document;
          const submit = Array.from(submitScope.querySelectorAll(
            'button,input[type="submit"],input[type="button"]'))
            .filter(el => visible(el) && (/bestätigen|anmelden|login/i.test(
              el.innerText || el.value || el.getAttribute('aria-label') || '') ||
              el.type === 'submit'))
            .sort((a, b) => (a.disabled ? 1 : 0) - (b.disabled ? 1 : 0))[0];
          return username && password && submit ? {
            username, password, submit,
            filled: Boolean(username.value && password.value),
            submitEnabled: !submit.disabled
          } : null;
        """, 'args': []})

    def submit_saved_magenta_login_once(self):
        """Submit only an already-autofilled official login form, without reading values."""
        with self._lock:
            self._require_magenta_origin()
            fields = self._magenta_login_fields()
            if (not fields or fields.get('filled') is not True or
                    fields.get('submitEnabled') is not True):
                return False
            self._request('POST', f"/element/{self._element_id(fields['submit'])}/click")
            return True

    @staticmethod
    def _element_id(element):
        if not isinstance(element, dict):
            raise BrowserControlError('Magenta login form control was not found')
        value = (element.get('element-6066-11e4-a52e-4f735466cecf') or
                 element.get('ELEMENT'))
        if not isinstance(value, str):
            raise BrowserControlError('Magenta login form control was not found')
        return value

    def _wait_for_magenta_login_fields(self, timeout=15.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            fields = self._magenta_login_fields()
            if fields:
                return fields
            time.sleep(0.25)
        return None

    def enter_magenta_credentials(self, username, password):
        """Use Magenta's visible sign-in form; never inspect or log field values."""
        with self._lock:
            self.magenta_stage = 'checking the current Magenta page'
            if not self.stream_handle:
                self.open_stream(MAGENTA_HOME_URL)
            self._request('POST', '/window', {'handle': self.stream_handle})
            self._require_magenta_origin()

            # The public TV home page has an Anmelden control; a direct player
            # route can first show a card-style onboarding choice. Magenta has
            # used non-button elements for these cards, so activate the exact
            # username/password label across standard and custom controls.
            self.magenta_stage = 'checking for the username and password form'
            fields = self._magenta_login_fields()
            if not fields:
                # The public landing page first opens Magenta's onboarding
                # choices. Activate that transition, then the username/password
                # choice. Poll between actions so the next click is never sent
                # to a stale page while the SPA is changing views.
                self.magenta_stage = 'opening Magenta sign-in options'
                self._activate_magenta_control('anmelden')
                self.magenta_stage = 'waiting for Magenta sign-in options'
                fields = self._wait_for_magenta_login_fields(timeout=6.0)
            if not fields:
                self.magenta_stage = 'selecting username and password sign-in'
                self._activate_magenta_control('benutzername\\s+und\\s+passwort')
                self.magenta_stage = 'waiting for the username and password form'
                fields = self._wait_for_magenta_login_fields(timeout=10.0)
            if not fields:
                # A failed first activation can leave the homepage unchanged.
                # One verified retry handles transient overlays/late hydration.
                self.magenta_stage = 'retrying Magenta sign-in options'
                self._activate_magenta_control('anmelden')
                self.magenta_stage = 'waiting for Magenta sign-in options'
                fields = self._wait_for_magenta_login_fields(timeout=6.0)
            if not fields:
                self.magenta_stage = 'retrying username and password sign-in'
                self._activate_magenta_control('benutzername\\s+und\\s+passwort')
                self.magenta_stage = 'waiting for the username and password form'
                fields = self._wait_for_magenta_login_fields(timeout=10.0)

            if not fields:
                raise BrowserControlError('Magenta did not show a supported username/password form')

            self._require_magenta_origin()
            time.sleep(MAGENTA_FORM_SETTLE_SECONDS)

            for name, value in (('username', username), ('password', password)):
                # The provider may replace form controls after each edit.
                # Obtain a fresh element reference for each field.
                self.magenta_stage = f'locating the {name} field'
                fields = self._magenta_login_fields()
                if not fields:
                    raise BrowserControlError('Magenta login form disappeared during entry')
                element_id = self._element_id(fields[name])
                path = f'/element/{element_id}'
                self.magenta_stage = f'clearing the {name} field'
                self._request('POST', path + '/clear')
                self.magenta_stage = f'locating the {name} field after clearing'
                fields = self._magenta_login_fields()
                if not fields:
                    raise BrowserControlError('Magenta login form disappeared during entry')
                path = f"/element/{self._element_id(fields[name])}"
                self.magenta_stage = f'entering the {name}'
                self._request('POST', path + '/value', {'text': value, 'value': list(value)})

            time.sleep(MAGENTA_CREDENTIAL_SETTLE_SECONDS)
            self.magenta_stage = 'waiting for confirmation to become available'
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                fields = self._magenta_login_fields()
                if (fields and fields.get('filled') is True and
                        fields.get('submitEnabled') is True):
                    submit_id = self._element_id(fields['submit'])
                    break
                time.sleep(0.2)
            else:
                raise BrowserControlError(
                    'Magenta did not accept both credential fields or enable confirmation')

            self.magenta_stage = 'clicking the confirmation button'
            self._request('POST', f'/element/{submit_id}/click')
            self.magenta_stage = 'waiting for Magenta to respond'
            time.sleep(MAGENTA_RESULT_SETTLE_SECONDS)
            return 'submitted'

    def _require_magenta_origin(self):
        parts = urlsplit(str(self._request('GET', '/url')))
        host = (parts.hostname or '').lower()
        if (parts.scheme != 'https' or
                not (host == 'magenta.at' or host.endswith('.magenta.at'))):
            raise BrowserControlError('Magenta sign-in page is not on an official HTTPS domain')

    def present_stream(self):
        if self.staging:
            with self._lock:
                self._request('POST', '/window', {'handle': self.stream_handle})
                self._request('POST', '/window/rect', self._stage_geometry[1])

    def wait_for_stream_document(self, timeout=20.0):
        """Keep the provider window staged until its initial document is ready."""
        if not self.stream_handle:
            raise BrowserControlError('provider tab is not open')
        with self._lock:
            self._request('POST', '/window', {'handle': self.stream_handle})
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                ready = self._request('POST', '/execute/sync', {
                    'script': 'return document.readyState !== "loading" && '
                              'Boolean(document.body && document.body.childElementCount);',
                    'args': []
                })
                if ready is True:
                    return
                time.sleep(0.1)
        raise BrowserControlError('Provider page did not become ready before presentation')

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
        values = {'Space': '\uE00D', 'Tab': '\uE004', 'Enter': '\uE007'}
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

    def close_stream(self, *, show_dashboard=True):
        with self._lock:
            handle = self.stream_handle
            self.stream_handle = None
            try:
                if handle and self.session_id:
                    try:
                        self._request('POST', '/window', {'handle': handle})
                        self._request('DELETE', '/window')
                    except BrowserControlError:
                        pass
                    if show_dashboard:
                        try:
                            self.focus_dashboard()
                            self._request('POST', '/execute/sync', {
                                'script': 'return window.tvFormicShowDashboard?.() || false;',
                                'args': []
                            })
                        except BrowserControlError:
                            pass
            finally:
                # Keep the session's staging geometry allocated between
                # playback attempts. Creating/removing it on every channel
                # switch briefly changes the X root framebuffer.
                self.staging = False
                self._stage_geometry = None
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


class _X11ClientData(ctypes.Union):
    _fields_ = [('b', ctypes.c_char * 20), ('s', ctypes.c_short * 10),
                ('l', ctypes.c_long * 5)]


class _X11ClientMessage(ctypes.Structure):
    _fields_ = [('type', ctypes.c_int), ('serial', ctypes.c_ulong),
                ('send_event', ctypes.c_int), ('display', ctypes.c_void_p),
                ('window', ctypes.c_ulong), ('message_type', ctypes.c_ulong),
                ('format', ctypes.c_int), ('data', _X11ClientData)]


class _X11Event(ctypes.Union):
    _fields_ = [('type', ctypes.c_int), ('key', _X11KeyEvent),
                ('client', _X11ClientMessage),
                ('pad', ctypes.c_long * 24)]


def _active_x11_window(display_name):
    """Return the active top-level X11 window, if an EWMH window manager is present."""
    x11 = ctypes.CDLL('libX11.so.6')
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x11.XDefaultRootWindow.restype = ctypes.c_ulong
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XGetWindowProperty.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_long,
        ctypes.c_long, ctypes.c_int, ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int),
        ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
        ctypes.POINTER(ctypes.c_void_p)]
    x11.XGetWindowProperty.restype = ctypes.c_int
    x11.XFree.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.restype = ctypes.c_int
    display = x11.XOpenDisplay(display_name.encode())
    if not display:
        return None
    try:
        root = x11.XDefaultRootWindow(display)
        atom = x11.XInternAtom(display, b'_NET_ACTIVE_WINDOW', 0)
        actual_type = ctypes.c_ulong()
        actual_format = ctypes.c_int()
        count = ctypes.c_ulong()
        remaining = ctypes.c_ulong()
        value = ctypes.c_void_p()
        status = x11.XGetWindowProperty(
            display, root, atom, 0, 1, 0, 0,
            ctypes.byref(actual_type), ctypes.byref(actual_format),
            ctypes.byref(count), ctypes.byref(remaining), ctypes.byref(value))
        if status != 0 or actual_format.value != 32 or not count.value or not value:
            return None
        return int(ctypes.cast(value, ctypes.POINTER(ctypes.c_ulong)).contents.value)
    finally:
        if 'value' in locals() and value:
            x11.XFree(value)
        x11.XCloseDisplay(display)


class X11RemoteKeys:
    """Grab Home/back/menu/channel keys while Firefox owns the display."""

    _ACTIONS = {'Home': 'home', 'Escape': 'back', 'm': 'menu',
                'Page_Up': 'channel_up', 'Page_Down': 'channel_down',
                **{str(i): f'digit_{i}' for i in range(10)},
                **{f'KP_{i}': f'digit_{i}' for i in range(10)}}

    def __init__(self, display=None):
        self.display_name = display or os.environ.get('DISPLAY')
        self._dashboard_window = None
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
        if self._dashboard_window is None:
            try:
                self._dashboard_window = _active_x11_window(self.display_name)
            except OSError:
                self._dashboard_window = None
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
        x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        x11.XInternAtom.restype = ctypes.c_ulong
        x11.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int,
                                   ctypes.c_long, ctypes.POINTER(_X11Event)]
        x11.XSendEvent.restype = ctypes.c_int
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
                        if (self._ACTIONS[key_name] in ('back', 'menu', 'home') and
                                self._dashboard_window):
                            self._activate_dashboard(x11, display, root)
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

    def _activate_dashboard(self, x11, display, root):
        """Raise the retained dashboard without waiting for browser cleanup."""
        event = _X11Event()
        event.client.type = 33  # ClientMessage
        event.client.send_event = 1
        event.client.display = display
        event.client.window = self._dashboard_window
        event.client.message_type = x11.XInternAtom(display, b'_NET_ACTIVE_WINDOW', 0)
        event.client.format = 32
        event.client.data.l[0] = 1  # Application activation request
        event.client.data.l[1] = 0  # CurrentTime
        mask = (1 << 20) | (1 << 19)  # SubstructureRedirect/Notify
        x11.XSendEvent(display, root, 0, mask, ctypes.byref(event))
        x11.XFlush(display)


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
        self._magenta_saved_login_attempted = False
        self._magenta_credentials_attempted = False
        self._magenta_credentials_submitted_at = None
        self._can_present = lambda: True

    def set_action_handler(self, handler):
        self._handler = handler

    def cancel_input(self):
        request = getattr(self._keys, 'request_stop', None)
        if request:
            request()

    def set_cancellation_check(self, checker):
        self._can_present = checker

    def magenta_login(self, username, password):
        """Open Magenta and submit SSH-prompted credentials in its visible form."""
        if not isinstance(username, str) or not username.strip() or len(username) > 512:
            raise ValueError('Magenta username is invalid')
        if not isinstance(password, str) or not password or len(password) > 2048:
            raise ValueError('Magenta password is invalid')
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
                self._session.magenta_stage = 'connecting to Firefox'
                self._session.connect()
            self._session.magenta_stage = 'opening the Magenta page'
            self._session.open_stream(MAGENTA_HOME_URL)
            if self._session.staging:
                self._session.magenta_stage = 'waiting for the Magenta page to load'
                self._session.wait_for_stream_document()
            self._session.magenta_stage = 'showing the Magenta page'
            self._session.present_stream()
            result = self._session.enter_magenta_credentials(username, password)
            self._session.magenta_stage = 'returning to the dashboard'
            self._session.close_stream(show_dashboard=True)
            self._status = PlaybackStatus('stopped')
            return result
        except (BrowserControlError, OSError) as exc:
            stage = (self._session.magenta_stage if self._session is not None else
                     'connecting to Firefox')
            _LOG.warning('Magenta sign-in failed at stage %s (%s)', stage,
                         type(exc).__name__)
            if isinstance(exc, BrowserControlError):
                detail = str(exc)
                if detail == 'Magenta did not show a supported username/password form':
                    message = 'Magenta did not show a recognizable username/password form.'
                elif detail == 'Provider page did not become ready before presentation':
                    message = 'Magenta did not finish loading before the sign-in flow timed out.'
                elif detail.startswith('Magenta did not accept both credential fields'):
                    message = ('Magenta showed the form, but both fields were not accepted '
                               'or confirmation did not become available.')
                else:
                    category = detail.removeprefix('Firefox WebDriver: ') if detail.startswith('Firefox WebDriver: ') else None
                    message = f'Magenta sign-in failed while {stage}.'
                    if category:
                        message += f' Firefox reported: {category}.'
            else:
                message = 'Firefox communication failed during Magenta sign-in.'
            raise MagentaSignInError(message) from exc

    def open_provider_login(self, provider_name, url):
        """Show an approved provider login page without collecting credentials."""
        parts = urlsplit(url) if isinstance(url, str) else None
        if (provider_name != 'magenta' or parts is None or parts.scheme != 'https' or
                parts.hostname != 'tv.magenta.at' or parts.username or parts.password):
            raise BrowserControlError('Provider login URL is not approved')
        try:
            self._token += 1
            token = self._token
            self._status = PlaybackStatus('loading')

            def forward(action):
                if token == self._token and self._handler is not None and self._status.state == 'manual':
                    self._handler(action)

            self._keys.start(forward)
            if self._session is None:
                self._session = self._session_factory()
                self._session.connect()
            self._session.open_stream(url)
            if self._session.staging:
                self._session.wait_for_stream_document()
            self._session.present_stream()
            self._source = None
            self._presented = True
            self._status = PlaybackStatus('manual', 'explicit_provider_login')
            return self._status
        except (BrowserControlError, OSError) as exc:
            _LOG.warning('Provider login page could not be opened: %s', type(exc).__name__)
            raise BrowserControlError('Provider login page could not be opened safely') from exc

    def return_to_dashboard(self):
        self._close_stream(show_dashboard=True)
        self._status = PlaybackStatus('stopped')

    def play(self, source):
        url = source.get('url')
        if not isinstance(url, str) or urlsplit(url).scheme not in ('http', 'https'):
            self._status = PlaybackStatus('unavailable', 'invalid_source')
            return
        self._token += 1
        self._close_stream(show_dashboard=False)
        self._status = PlaybackStatus('stopped')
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
            self._magenta_saved_login_attempted = False
            self._magenta_credentials_attempted = False
            self._magenta_credentials_submitted_at = None
            self._status = PlaybackStatus('loading')
        except (BrowserControlError, OSError) as exc:
            _LOG.warning('Official browser playback could not start: %s', exc)
            self._close_stream(show_dashboard=False)
            self._status = PlaybackStatus('unsupported', 'browser_control_unavailable')

    def _close_stream(self, *, show_dashboard=True):
        try:
            self._keys.stop()
        except Exception:
            pass
        if self._session is not None:
            self._session.close_stream(show_dashboard=show_dashboard)

    def status(self):
        if self._status.error == 'explicit_provider_login':
            return self._status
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
            provider_access = (decision.status.state == 'manual' and
                               decision.status.error == 'provider_access_required')
            if provider_access:
                if not self._magenta_credentials_attempted:
                    self._magenta_credentials_attempted = True
                    try:
                        credentials = load_magenta()
                    except (OSError, ValueError) as exc:
                        _LOG.warning('Could not read stored Magenta credentials: %s',
                                     type(exc).__name__)
                        credentials = None
                    if credentials:
                        try:
                            self._session.enter_magenta_credentials(*credentials)
                            self._magenta_credentials_submitted_at = self._clock()
                            self._started_at = self._magenta_credentials_submitted_at
                            self._last_progress = None
                            self._last_progress_at = self._started_at
                            self._status = PlaybackStatus('loading')
                            return self._status
                        except (BrowserControlError, OSError) as exc:
                            _LOG.warning('Stored Magenta sign-in could not be submitted: %s',
                                         type(exc).__name__)
                if self._magenta_credentials_submitted_at is not None:
                    if self._clock() - self._magenta_credentials_submitted_at < self._startup_timeout:
                        self._status = PlaybackStatus('loading')
                        return self._status
                    self._status = PlaybackStatus('unavailable', 'provider_access_required')
                    return self._status
                if not self._magenta_saved_login_attempted:
                    self._magenta_saved_login_attempted = True
                    try:
                        if self._session.submit_saved_magenta_login_once():
                            self._status = PlaybackStatus('loading')
                            return self._status
                    except (BrowserControlError, OSError):
                        pass
                self._status = PlaybackStatus('unavailable', 'provider_access_required')
                return self._status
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
        self._close_stream(show_dashboard=True)
        self._status = PlaybackStatus('stopped')

    def is_current_event(self, token):
        return (self._status.state in ('loading', 'playing', 'manual') and
                token == self._token)

    def shutdown(self):
        self.stop()
        if self._session is not None:
            self._session.close()
            self._session = None
