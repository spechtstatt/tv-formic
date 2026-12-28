"""Shared, player-independent state for local television interaction."""
from __future__ import annotations

from threading import RLock, Timer
import logging
import time

from .playback import PlaybackStatus, Player

_LOG = logging.getLogger(__name__)
_RETRYABLE_UNKNOWN = {'player_not_detected', 'video_not_ready', 'video_not_advancing',
                      'browser_unresponsive'}
_VISIBLE_ERRORS = _RETRYABLE_UNKNOWN | {
    'unsupported_source', 'browser_control_unavailable', 'browser_media_error',
    'play_action_required', 'invalid_source', 'provider_access_required',
}


class Controller:
    def __init__(self, config, player: Player, mode: str = "simulation", *,
                 state_store=None, clock=time.monotonic, wall_clock=time.time,
                 status_ttl=3600.0, failure_notice_seconds=4.0,
                 retry_limit=2, retry_base=1.0, startup_timeout=50.0):
        if not config.channels:
            raise ValueError('At least one channel is required')
        self.config = config
        self.player = player
        self.mode = mode
        self._playback = PlaybackStatus("stopped")
        self.state_store = state_store
        self._clock = clock
        self._wall_clock = wall_clock
        self._status_ttl = status_ttl
        self._failure_notice_seconds = failure_notice_seconds
        self._retry_limit = retry_limit
        self._retry_base = retry_base
        self._startup_timeout = startup_timeout
        self._automatic_retries = 0
        self._retry_due = None
        self.selected_index = self._restored_index()
        self.playing_index: int | None = None
        self._play_started_at = None
        self.view = 'menu'
        self._states = ['available'] * len(config.channels)
        self._status_checked_at: list[float | None] = [None] * len(config.channels)
        self._last_failed_at: list[float | None] = [None] * len(config.channels)
        self._status_reasons: list[str | None] = [None] * len(config.channels)
        self._failure_counts = [0] * len(config.channels)
        self._needs_attention = [False] * len(config.channels)
        self._failure_return_due = None
        self._failure_recorded = False
        self._explicit_login_active = False
        self._restore_unavailable_states()
        self._lock = RLock()
        self._number_digits = ''
        self._number_timer = None
        self._number_generation = 0

    def _restore_unavailable_states(self):
        if self.state_store is None:
            return
        try:
            failures = self.state_store.load_unavailable_since()
            health = self.state_store.load_channel_failures()
        except (AttributeError, OSError):
            failures, health = {}, {}
        now_wall = self._wall_clock()
        kept = {}
        for index, channel in enumerate(self.config.channels):
            saved = health.get(channel.id, {})
            failed_at = saved.get('failed_at', failures.get(channel.id))
            if failed_at is None:
                continue
            self._failure_counts[index] = saved.get('count', 1)
            self._status_reasons[index] = saved.get('reason', 'unknown')
            self._needs_attention[index] = (saved.get('needs_attention', False) or
                                            self._failure_counts[index] >= 3)
            self._last_failed_at[index] = failed_at
            age = max(0.0, now_wall - failed_at)
            if self._needs_attention[index] or age < self._status_ttl:
                self._states[index] = 'unavailable'
                self._status_checked_at[index] = failed_at
                kept[channel.id] = failed_at
        if kept != failures:
            self._save_unavailable_states(kept)

    def _save_unavailable_states(self, values=None):
        if self.state_store is None:
            return
        if values is None:
            values = {
                channel.id: self._status_checked_at[index]
                for index, channel in enumerate(self.config.channels)
                if self._states[index] == 'unavailable' and
                self._status_checked_at[index] is not None
            }
        try:
            self.state_store.save_unavailable_since(values)
        except (AttributeError, OSError):
            _LOG.warning('Could not save temporary channel failures', exc_info=True)

    def _save_channel_failures(self):
        if self.state_store is None:
            return
        values = {}
        for index, channel in enumerate(self.config.channels):
            failed_at = self._last_failed_at[index]
            if self._failure_counts[index] > 0 and failed_at is not None:
                values[channel.id] = {
                    'count': self._failure_counts[index],
                    'failed_at': failed_at,
                    'reason': self._status_reasons[index] or 'unknown',
                    'needs_attention': self._needs_attention[index],
                }
        try:
            self.state_store.save_channel_failures(values)
        except (AttributeError, OSError):
            _LOG.warning('Could not save channel failure details', exc_info=True)

    def _restored_index(self):
        if self.state_store is not None:
            channel_id = self.state_store.load_channel_id()
            for index, channel in enumerate(self.config.channels):
                if channel.id == channel_id:
                    return index
        return 0

    def _persist_selection(self):
        if self.state_store is not None:
            try:
                self.state_store.save_channel_id(self.config.channels[self.selected_index].id)
            except OSError:
                _LOG.warning('Could not save last selected channel', exc_info=True)

    def _set_channel_state(self, index, state, *, observed=False, new_failure=False):
        previous = self._states[index]
        persist = False
        if state == 'unavailable':
            if observed and (new_failure or previous != 'unavailable' or
                             self._status_checked_at[index] is None):
                self._status_checked_at[index] = self._wall_clock()
                self._last_failed_at[index] = self._status_checked_at[index]
                persist = True
            if new_failure:
                self._failure_counts[index] += 1
                self._status_reasons[index] = self._playback.error or 'source_unavailable'
                self._needs_attention[index] = self._failure_counts[index] >= 3
                self._save_channel_failures()
        elif state == 'available':
            if observed:
                self._failure_counts[index] = 0
                self._status_reasons[index] = None
                self._needs_attention[index] = False
                self._last_failed_at[index] = None
                self._save_channel_failures()
            if previous == 'unavailable' or observed:
                self._status_checked_at[index] = None
                persist = True
            elif observed:
                self._status_checked_at[index] = self._wall_clock()
        elif observed:
            self._status_checked_at[index] = self._wall_clock()
        self._states[index] = state
        if persist:
            self._save_unavailable_states()

    def _expire_statuses(self):
        now = self._wall_clock()
        changed = False
        for index, status in enumerate(self._states):
            checked_at = self._status_checked_at[index]
            if (status == 'unavailable' and checked_at is not None and
                    now - checked_at > self._status_ttl and not self._needs_attention[index]):
                self._states[index] = 'available'
                self._status_checked_at[index] = None
                changed = True
        if changed:
            self._save_unavailable_states()

    def _reset_retry_state(self):
        self._automatic_retries = 0
        self._retry_due = None

    def _retry_if_due(self):
        if (self._retry_due is not None and self._clock() >= self._retry_due and
                self._automatic_retries < self._retry_limit):
            self._automatic_retries += 1
            self._retry_due = None
            self.player.retry()
            return True
        return False

    def _refresh(self):
        if self._explicit_login_active:
            return
        if self.playing_index is None:
            return
        index = self.playing_index
        self._playback = self.player.status()
        state = self._playback.state
        engine = self.config.channels[index].source.get('engine')

        if state == 'playing':
            self._play_started_at = None
            self._set_channel_state(index, 'available', observed=True)
            self._failure_return_due = None
            self._failure_recorded = False
            self._reset_retry_state()
            return

        if state == 'loading':
            now = self._clock()
            if self._play_started_at is None:
                self._play_started_at = now
            if (self._play_started_at is not None and
                    now - self._play_started_at >= self._startup_timeout):
                try:
                    self.player.stop()
                except Exception:
                    _LOG.warning('Could not stop player after startup timeout', exc_info=True)
                self._playback = PlaybackStatus('unavailable', 'startup_timeout')
                self._set_channel_state(index, 'unavailable', observed=True,
                                        new_failure=not self._failure_recorded)
                self._failure_recorded = True
                self._retry_due = None
                self._failure_return_due = now + self._failure_notice_seconds
                return
            if self._states[index] != 'unavailable':
                self._set_channel_state(index, 'loading', observed=True)
            self._retry_due = None
            return

        retryable = (state in ('unavailable', 'stopped') or
                     (state == 'unknown' and self._playback.error in _RETRYABLE_UNKNOWN))
        automatic_retry = retryable and engine != 'browser'
        if automatic_retry and self._automatic_retries < self._retry_limit:
            if self._retry_due is None:
                delay = self._retry_base * (2 ** self._automatic_retries)
                self._retry_due = self._clock() + delay
                self._playback = PlaybackStatus('loading')
                if self._states[index] != 'unavailable':
                    self._set_channel_state(index, 'loading', observed=True)
                return
            if self._retry_if_due():
                self._playback = self.player.status()
                retry_state = self._playback.state
                if retry_state == 'playing':
                    return self._refresh()
                if retry_state == 'loading':
                    if self._states[index] != 'unavailable':
                        self._set_channel_state(index, 'loading', observed=True)
                    return
                if self._automatic_retries < self._retry_limit:
                    delay = self._retry_base * (2 ** self._automatic_retries)
                    self._retry_due = self._clock() + delay
                    self._playback = PlaybackStatus('loading')
                    return
            else:
                self._playback = PlaybackStatus('loading')
                return

        terminal_failure = (state in ('manual', 'unavailable', 'unsupported', 'stopped') or
                            (state == 'unknown' and self._playback.error is not None))
        if terminal_failure:
            self._play_started_at = None
            error = self._playback.error or 'source_unavailable'
            self._playback = PlaybackStatus('unavailable', error)
            self._set_channel_state(index, 'unavailable', observed=True,
                                    new_failure=not self._failure_recorded)
            self._failure_recorded = True
            self._retry_due = None
            if self._failure_return_due is None:
                self._failure_return_due = self._clock() + self._failure_notice_seconds
            elif self._clock() >= self._failure_return_due:
                self._return_to_dashboard()
            return

        self._retry_due = None

    def _return_to_dashboard(self):
        self._stop()
        self._explicit_login_active = False
        self.playing_index = None
        self._play_started_at = None
        self._playback = PlaybackStatus('stopped')
        self.view = 'menu'
        self._failure_return_due = None

    def _stop(self):
        if self.playing_index is not None and self._states[self.playing_index] == 'loading':
            self._set_channel_state(self.playing_index, 'available')
        self.player.stop()
        self._play_started_at = None
        self._reset_retry_state()
        self._failure_return_due = None

    def _play_selected(self, *, explicit_retry=False):
        if self._needs_attention[self.selected_index] and not explicit_retry:
            return
        self._stop()
        self.playing_index = self.selected_index
        self._play_started_at = self._clock()
        self._failure_recorded = False
        self._persist_selection()
        self.player.play(self.config.channels[self.selected_index].source)
        self.view = 'playing'
        self._refresh()

    def _clear_number_input(self):
        self._number_generation += 1
        if self._number_timer is not None:
            self._number_timer.cancel()
        self._number_timer = None
        self._number_digits = ''

    def _select_number(self, number):
        for index, channel in enumerate(self.config.channels):
            if getattr(channel, 'number', None) == number:
                self.selected_index = index
                if self.view != 'playing' or self.playing_index != index:
                    self._play_selected()
                return

    def _number_timeout(self, expected, generation):
        with self._lock:
            if self._number_digits != expected or self._number_generation != generation:
                return
            self._clear_number_input()
            self._select_number(int(expected))

    def _enter_digit(self, digit):
        digits = self._number_digits + digit
        numbers = [str(c.number) for c in self.config.channels
                   if getattr(c, 'number', None) is not None]
        matches = [number for number in numbers if number.startswith(digits)]
        self._clear_number_input()
        if not matches:
            return
        if digits in matches and not any(number != digits for number in matches):
            self._select_number(int(digits))
            return
        self._number_digits = digits
        self._number_timer = Timer(1.2, self._number_timeout, args=(digits, self._number_generation))
        self._number_timer.daemon = True
        self._number_timer.start()

    def action(self, action: str, columns: int = 1):
        with self._lock:
            self._refresh()
            self._expire_statuses()
            count = len(self.config.channels)
            if action.startswith('digit_') and len(action) == 7 and action[-1] in '0123456789':
                self._enter_digit(action[-1])
            elif action in ('up', 'down') and self.view == 'menu':
                self._clear_number_input()
                columns = max(1, min(columns, count))
                rows = (count + columns - 1) // columns
                row, column = divmod(self.selected_index, columns)
                row = (row + (-1 if action == 'up' else 1)) % rows
                self.selected_index = min(row * columns + column, count - 1)
                self._persist_selection()
            elif action in ('left', 'right') and self.view == 'menu':
                self._clear_number_input()
                self.selected_index = (self.selected_index + (-1 if action == 'left' else 1)) % count
                self._persist_selection()
            elif action == 'confirm':
                self._clear_number_input()
                if self.view == 'menu':
                    self._play_selected()
            elif action in ('channel_up', 'channel_down'):
                self._clear_number_input()
                self.selected_index = (self.selected_index + (1 if action == 'channel_up' else -1)) % count
                self._persist_selection()
                if self.view == 'playing':
                    self._play_selected()
            elif action in ('back', 'menu', 'home'):
                self._clear_number_input()
                self._return_to_dashboard()
            elif action not in ('up', 'down', 'left', 'right', 'confirm'):
                raise ValueError('Unknown action')
            return self.snapshot()

    def snapshot(self):
        with self._lock:
            self._refresh()
            self._expire_statuses()
            return {
                'mode': self.mode,
                'playback_state': self._playback.state,
                'playback_error': (self._playback.error
                                   if self._playback.error in _VISIBLE_ERRORS else None),
                'provider_login_active': self._explicit_login_active,
                'language': self.config.language,
                'channels': [
                    {'id': channel.id, 'name': channel.name, 'icon': channel.icon,
                     'number': getattr(channel, 'number', None),
                     'thumbnail': getattr(channel, 'thumbnail', None),
                     'symbol': getattr(channel, 'symbol', None),
                     'tile_style': getattr(channel, 'tile_style', 'slate'),
                     'tile_label': getattr(channel, 'tile_label', None),
                     'tile_title': getattr(channel, 'tile_title', None),
                     'tile_subtitle': getattr(channel, 'tile_subtitle', None),
                     'status': self._states[i],
                     'status_checked_at': self._status_checked_at[i],
                     'status_reason': self._status_reasons[i],
                     'failure_count': self._failure_counts[i],
                     'needs_attention': self._needs_attention[i],
                     'retry_after': (self._status_checked_at[i] + self._status_ttl
                                     if self._states[i] == 'unavailable' and
                                     self._status_checked_at[i] is not None and
                                     not self._needs_attention[i] else None)}
                    for i, channel in enumerate(self.config.channels)
                ],
                'selected_index': self.selected_index,
                'view': self.view,
            }

    def shutdown(self):
        """Stop only the player owned by this controller."""
        with self._lock:
            self._clear_number_input()
            self._stop()
            shutdown = getattr(self.player, 'shutdown', None)
            if shutdown:
                shutdown()
            self.playing_index = None
            self._playback = PlaybackStatus("stopped")

    def player_action(self, action, token):
        """Ignore an MPV key event if its process was superseded while queued."""
        with self._lock:
            if not self.player.is_current_event(token):
                return self.snapshot()
            return self.action(action)

    def magenta_login(self, username, password):
        """Open Magenta sign-in in the existing browser profile."""
        with self._lock:
            self._clear_number_input()
            self._return_to_dashboard()
        self.player.magenta_login(username, password)
        with self._lock:
            self._explicit_login_active = True
            self._playback = PlaybackStatus('manual', 'explicit_provider_login')
            return self.snapshot()

    def magenta_home(self):
        """Return the controlled Firefox window to the dashboard from SSH."""
        return self.playback_recover()

    def playback_recover(self):
        """Return the controlled player/browser to the dashboard explicitly."""
        with self._lock:
            self._clear_number_input()
            self._return_to_dashboard()
            return_to_dashboard = getattr(self.player, 'return_to_dashboard', None)
            if callable(return_to_dashboard):
                return_to_dashboard()
            return self.snapshot()

    def retry_channel(self, channel_id):
        """Explicitly retry a channel, including one needing operator attention."""
        with self._lock:
            index = next((i for i, channel in enumerate(self.config.channels)
                          if channel.id == channel_id), None)
            if index is None:
                raise ValueError('unknown channel ID')
            self._clear_number_input()
            self.selected_index = index
            self._persist_selection()
            self._play_selected(explicit_retry=True)
            return self.snapshot()

    def provider_login(self, provider_name):
        """Explicitly show an approved provider login page in Firefox."""
        with self._lock:
            self._clear_number_input()
            self._return_to_dashboard()
            operation = getattr(self.player, 'open_provider_login', None)
            if not callable(operation):
                raise RuntimeError('provider login is unavailable')
            operation(provider_name)
            self._explicit_login_active = True
            self._playback = PlaybackStatus('manual', 'explicit_provider_login')
            return self.snapshot()
