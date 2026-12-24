"""Shared, player-independent state for local television interaction."""
from __future__ import annotations

from threading import RLock

from .playback import Player


class Controller:
    def __init__(self, config, player: Player):
        if not config.channels:
            raise ValueError('At least one channel is required')
        self.config = config
        self.player = player
        self.selected_index = 0
        self.playing_index: int | None = None
        self.view = 'menu'
        self._states = ['unknown'] * len(config.channels)
        self._lock = RLock()

    def _refresh(self):
        if self.playing_index is not None:
            state = self.player.status().state
            self._states[self.playing_index] = {
                'playing': 'available', 'loading': 'loading',
                'unavailable': 'unavailable', 'stopped': 'unknown',
            }.get(state, 'unknown')

    def _stop(self):
        if self.playing_index is not None and self._states[self.playing_index] == "loading":
            self._states[self.playing_index] = "unknown"
        self.player.stop()

    def _play_selected(self):
        self._stop()
        self.playing_index = self.selected_index
        self.player.play(self.config.channels[self.selected_index].source)
        self.view = 'playing'
        self._refresh()

    def action(self, action: str, columns: int = 1):
        with self._lock:
            self._refresh()
            count = len(self.config.channels)
            if action in ('up', 'down') and self.view == 'menu':
                columns = max(1, min(columns, count))
                rows = (count + columns - 1) // columns
                row, column = divmod(self.selected_index, columns)
                row = (row + (-1 if action == 'up' else 1)) % rows
                self.selected_index = min(row * columns + column, count - 1)
            elif action in ('left', 'right') and self.view == 'menu':
                self.selected_index = (self.selected_index + (-1 if action == 'left' else 1)) % count
            elif action == 'confirm':
                if self.view == 'menu':
                    self._play_selected()
                elif self.playing_index is not None and self._states[self.playing_index] == 'unavailable':
                    self.player.retry()
                    self._refresh()
            elif action in ('channel_up', 'channel_down'):
                self.selected_index = (self.selected_index + (1 if action == 'channel_up' else -1)) % count
                if self.view == 'playing':
                    self._play_selected()
            elif action in ('back', 'menu', 'home'):
                self._stop()
                self.playing_index = None
                self.view = 'menu'
            elif action not in ('up', 'down', 'left', 'right', 'confirm'):
                raise ValueError('Unknown action')
            return self.snapshot()

    def snapshot(self):
        with self._lock:
            self._refresh()
            return {
                'mode': 'simulation',
                'language': self.config.language,
                'channels': [
                    {'id': channel.id, 'name': channel.name, 'icon': channel.icon,
                     'status': self._states[i]}
                    for i, channel in enumerate(self.config.channels)
                ],
                'selected_index': self.selected_index,
                'view': self.view,
            }
