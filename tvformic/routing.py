"""Select a player without letting the menu know provider details."""
from __future__ import annotations

from .playback import PlaybackStatus, Player


class DirectPlayerRouter:
    """Use MPV for configured direct sources; never pretend other sources play."""

    def __init__(self, mpv: Player):
        self.mpv = mpv
        self._active = False
        self._accept_events = False
        self._generation = 0
        self._handler = None
        self._source = None
        self._status = PlaybackStatus('stopped')

    def set_action_handler(self, handler):
        """Receive an action and run token; the controller validates the token."""
        self._handler = handler

    def is_current_event(self, token):
        return self._active and self._accept_events and token == self._generation

    def play(self, source: dict) -> None:
        self.stop()
        self._source = dict(source)
        if source.get('engine') != 'mpv':
            self._status = PlaybackStatus('unsupported', 'unsupported_source')
            return
        self._generation += 1
        token = self._generation
        self._active = True
        self._accept_events = True
        handler = self._handler
        self.mpv.set_action_handler(
            (lambda action: handler(action, token)) if handler is not None else None
        )
        self.mpv.play(source)

    def stop(self) -> None:
        self._generation += 1
        self._accept_events = False
        if self._active:
            self.mpv.stop()
        self._active = False
        self._status = PlaybackStatus('stopped')

    def status(self) -> PlaybackStatus:
        if not self._active:
            return self._status
        status = self.mpv.status()
        if status.state in ('unavailable', 'stopped'):
            self._accept_events = False
        return status

    def retry(self) -> None:
        if self._source is not None:
            self.play(self._source)
