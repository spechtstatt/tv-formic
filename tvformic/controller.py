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
                 state_store=None, clock=time.monotonic, status_ttl=300.0,
                 retry_limit=2, retry_base=1.0, manual_retry_interval=1.0):
        if not config.channels:
            raise ValueError('At least one channel is required')
        self.config = config
        self.player = player
        self.mode = mode
        self._playback = PlaybackStatus("stopped")
        self.state_store = state_store
        self._clock = clock
        self._status_ttl = status_ttl
        self._retry_limit = retry_limit
        self._retry_base = retry_base
        self._manual_retry_interval = manual_retry_interval
        self._last_retry_at = float("-inf")
        self._automatic_retries = 0
        self._retry_due = None
        self.selected_index = self._restored_index()
        self.playing_index: int | None = None
        self.view = 'menu'
        self._states = ['unknown'] * len(config.channels)
        self._status_times: list[float | None] = [None] * len(config.channels)
        self._status_checked_at: list[float | None] = [None] * len(config.channels)
        self._stale = [False] * len(config.channels)
        self._lock = RLock()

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

    def _set_channel_state(self, index, state, *, observed=False):
        self._states[index] = state
        self._status_times[index] = self._clock() if observed else None
        self._status_checked_at[index] = time.time() if observed else None
        self._stale[index] = False

    def _expire_statuses(self):
        now = self._clock()
        for index, status in enumerate(self._states):
            checked_at = self._status_times[index]
            if (status in ('available', 'unavailable') and checked_at is not None and
                    now - checked_at > self._status_ttl):
                self._states[index] = 'unknown'
                self._stale[index] = True

    def _reset_retry_state(self):
        self._automatic_retries = 0
        self._retry_due = None
        self._last_retry_at = float("-inf")

    def _retry_if_due(self):
        if (self._retry_due is not None and self._clock() >= self._retry_due and
                self._automatic_retries < self._retry_limit):
            self._automatic_retries += 1
            self._retry_due = None
            self.player.retry()
            return True
        return False

    def _refresh(self):
        if self.playing_index is not None:
            self._playback = self.player.status()
            state = self._playback.state
            mapped = {
                'playing': 'available', 'loading': 'loading',
                'unavailable': 'unavailable', 'stopped': 'unknown',
            }.get(state, 'unknown')
            if not (self._stale[self.playing_index] and state == 'unavailable'):
                if (mapped != self._states[self.playing_index] or
                        state in ('playing', 'loading')):
                    self._set_channel_state(self.playing_index, mapped, observed=state in {
                        'playing', 'loading', 'unavailable'
                    })
            retryable = (state == 'unavailable' or
                         (state == 'unknown' and self._playback.error in _RETRYABLE_UNKNOWN))
            engine = self.config.channels[self.playing_index].source.get('engine')
            automatic_retry = retryable and engine != 'browser'
            if automatic_retry and self._playback.error != 'unsupported_source':
                if self._automatic_retries < self._retry_limit:
                    if self._retry_due is None:
                        delay = self._retry_base * (2 ** self._automatic_retries)
                        self._retry_due = self._clock() + delay
                    elif self._retry_if_due():
                        self._playback = self.player.status()
                        retry_state = self._playback.state
                        retry_mapped = {
                            'playing': 'available', 'loading': 'loading',
                            'unavailable': 'unavailable', 'stopped': 'unknown',
                        }.get(retry_state, 'unknown')
                        self._set_channel_state(self.playing_index, retry_mapped,
                                                observed=retry_state in {
                                                    'playing', 'loading', 'unavailable'
                                                })
            else:
                self._retry_due = None

    def _stop(self):
        if self.playing_index is not None and (self._states[self.playing_index] == "loading" or
                (self.mode == "direct" and self._states[self.playing_index] == "available")):
            self._set_channel_state(self.playing_index, "unknown")
        self.player.stop()
        self._reset_retry_state()

    def _play_selected(self):
        self._stop()
        self.playing_index = self.selected_index
        self._persist_selection()
        self.player.play(self.config.channels[self.selected_index].source)
        self.view = 'playing'
        self._refresh()

    def action(self, action: str, columns: int = 1):
        with self._lock:
            self._refresh()
            now = self._clock()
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
                elif (self.playing_index is not None and
                      (self._playback.state == 'unavailable' or
                       (self._playback.state == 'unsupported' and
                        self._playback.error == 'browser_control_unavailable') or
                       (self._playback.state == 'unknown' and
                        self._playback.error in _RETRYABLE_UNKNOWN))):
                    if now - self._last_retry_at >= self._manual_retry_interval:
                        self._last_retry_at = now
                        self._retry_due = None
                        self._automatic_retries = 0
                        self.player.retry()
                        self._playback = self.player.status()
                        mapped = {
                            'playing': 'available', 'loading': 'loading',
                            'unavailable': 'unavailable', 'stopped': 'unknown',
                        }.get(self._playback.state, 'unknown')
                        self._set_channel_state(self.playing_index, mapped, observed=
                                                self._playback.state in {
                                                    'playing', 'loading', 'unavailable'
                                                })
            elif action in ('channel_up', 'channel_down'):
                self.selected_index = (self.selected_index + (1 if action == 'channel_up' else -1)) % count
                self._persist_selection()
                if self.view == 'playing':
                    self._play_selected()
            elif action in ('back', 'menu', 'home'):
                self._stop()
                self.playing_index = None
                self._playback = PlaybackStatus('stopped')
                self.view = 'menu'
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
                     'status': self._states[i],
                     'status_checked_at': self._status_checked_at[i],
                     'status_stale': self._stale[i]}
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
