"""Shared, player-independent state for local television interaction."""
from __future__ import annotations

from threading import RLock
import logging
import time

from .playback import PlaybackStatus, Player

_LOG = logging.getLogger(__name__)
_RETRYABLE_UNKNOWN = {'player_not_detected', 'video_not_ready', 'video_not_advancing',
                      'browser_unresponsive'}
_VISIBLE_ERRORS = _RETRYABLE_UNKNOWN | {
    'unsupported_source', 'browser_control_unavailable', 'browser_media_error',
    'play_action_required', 'invalid_source',
}


class Controller:
    def __init__(self, config, player: Player, mode: str = "simulation", *,
                 state_store=None, clock=time.monotonic, wall_clock=time.time,
                 status_ttl=3600.0, failure_notice_seconds=4.0,
                 retry_limit=2, retry_base=1.0):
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
        self._automatic_retries = 0
        self._retry_due = None
        self.selected_index = self._restored_index()
        self.playing_index: int | None = None
        self.view = 'menu'
        self._states = ['available'] * len(config.channels)
        self._status_checked_at: list[float | None] = [None] * len(config.channels)
        self._failure_return_due = None
        self._failure_recorded = False
        self._restore_unavailable_states()
        self._lock = RLock()

    def _restore_unavailable_states(self):
        if self.state_store is None:
            return
        try:
            failures = self.state_store.load_unavailable_since()
        except (AttributeError, OSError):
            return
        now_wall = self._wall_clock()
        kept = {}
        for index, channel in enumerate(self.config.channels):
            failed_at = failures.get(channel.id)
            if failed_at is None:
                continue
            age = max(0.0, now_wall - failed_at)
            if age < self._status_ttl:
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
                persist = True
        elif state == 'available':
            if previous == 'unavailable':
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
                    now - checked_at > self._status_ttl):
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
        if self.playing_index is None:
            return
        index = self.playing_index
        self._playback = self.player.status()
        state = self._playback.state
        engine = self.config.channels[index].source.get('engine')

        if state == 'playing':
            self._set_channel_state(index, 'available', observed=True)
            self._failure_return_due = None
            self._failure_recorded = False
            self._reset_retry_state()
            return

        if state == 'loading':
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
        self.playing_index = None
        self._playback = PlaybackStatus('stopped')
        self.view = 'menu'
        self._failure_return_due = None

    def _stop(self):
        if self.playing_index is not None and self._states[self.playing_index] == 'loading':
            self._set_channel_state(self.playing_index, 'available')
        self.player.stop()
        self._reset_retry_state()
        self._failure_return_due = None

    def _play_selected(self):
        self._stop()
        self.playing_index = self.selected_index
        self._failure_recorded = False
        self._persist_selection()
        self.player.play(self.config.channels[self.selected_index].source)
        self.view = 'playing'
        self._refresh()

    def action(self, action: str, columns: int = 1):
        with self._lock:
            self._refresh()
            self._expire_statuses()
            count = len(self.config.channels)
            if action in ('up', 'down') and self.view == 'menu':
                columns = max(1, min(columns, count))
                rows = (count + columns - 1) // columns
                row, column = divmod(self.selected_index, columns)
                row = (row + (-1 if action == 'up' else 1)) % rows
                self.selected_index = min(row * columns + column, count - 1)
                self._persist_selection()
            elif action in ('left', 'right') and self.view == 'menu':
                self.selected_index = (self.selected_index + (-1 if action == 'left' else 1)) % count
                self._persist_selection()
            elif action == 'confirm':
                if self.view == 'menu':
                    self._play_selected()
            elif action in ('channel_up', 'channel_down'):
                self.selected_index = (self.selected_index + (1 if action == 'channel_up' else -1)) % count
                self._persist_selection()
                if self.view == 'playing':
                    self._play_selected()
            elif action in ('back', 'menu', 'home'):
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
                'language': self.config.language,
                'channels': [
                    {'id': channel.id, 'name': channel.name, 'icon': channel.icon,
                     'thumbnail': getattr(channel, 'thumbnail', None),
                     'symbol': getattr(channel, 'symbol', None),
                     'tile_style': getattr(channel, 'tile_style', 'slate'),
                     'tile_label': getattr(channel, 'tile_label', None),
                     'tile_title': getattr(channel, 'tile_title', None),
                     'tile_subtitle': getattr(channel, 'tile_subtitle', None),
                     'status': self._states[i],
                     'status_checked_at': self._status_checked_at[i]}
                    for i, channel in enumerate(self.config.channels)
                ],
                'selected_index': self.selected_index,
                'view': self.view,
            }

    def shutdown(self):
        """Stop only the player owned by this controller."""
        with self._lock:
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
