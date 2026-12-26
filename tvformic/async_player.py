"""Serialize slow player work outside the controller's input path."""
from __future__ import annotations

import logging
import threading

from .playback import PlaybackStatus

LOG = logging.getLogger(__name__)


class AsyncPlayer:
    def __init__(self, player, poll_interval=1.0):
        self._player = player
        self._poll_interval = poll_interval
        self._condition = threading.Condition()
        self._generation = 0
        self._running_generation = -1
        self._desired = None
        self._status = PlaybackStatus('stopped')
        self._handler = None
        self._closing = False
        self._thread = threading.Thread(target=self._run, name='tvformic-player', daemon=True)
        self._player.set_action_handler(self._forward)
        self._thread.start()

    def set_action_handler(self, handler):
        self._handler = handler

    def _forward(self, action, token):
        with self._condition:
            generation = self._generation
            active = self._desired is not None and self._running_generation == generation
        if active and self._player.is_current_event(token) and self._handler:
            self._handler(action, generation)

    def is_current_event(self, token):
        with self._condition:
            return not self._closing and self._desired is not None and token == self._generation

    def play(self, source):
        with self._condition:
            self._generation += 1
            self._desired = dict(source)
            self._status = PlaybackStatus('loading')
            self._condition.notify_all()

    def stop(self):
        with self._condition:
            self._generation += 1
            self._desired = None
            self._status = PlaybackStatus('stopped')
            self._condition.notify_all()
        cancel_input = getattr(self._player, 'cancel_input', None)
        if cancel_input:
            cancel_input()

    def retry(self):
        with self._condition:
            source = self._desired
        if source is not None:
            self.play(source)

    def status(self):
        with self._condition:
            return self._status

    def _run(self):
        applied = -1
        try:
            while True:
                with self._condition:
                    if self._closing:
                        break
                    generation = self._generation
                    desired = self._desired
                try:
                    if generation != applied:
                        with self._condition:
                            self._running_generation = generation
                        if desired is None:
                            self._player.stop()
                        else:
                            self._player.play(desired)
                        applied = generation
                    with self._condition:
                        current = generation == self._generation and not self._closing
                    if current and desired is not None:
                        checker = getattr(self._player, 'set_cancellation_check', None)
                        if checker:
                            checker(lambda: self.is_current_event(generation))
                        status = self._player.status()
                        with self._condition:
                            if generation == self._generation and not self._closing:
                                self._status = status
                except Exception:
                    LOG.exception('Player operation failed')
                    with self._condition:
                        if generation == self._generation:
                            self._status = PlaybackStatus('unavailable', 'player_failure')
                    applied = generation
                with self._condition:
                    if not self._closing and generation == self._generation:
                        self._condition.wait(self._poll_interval if desired is not None else None)
        finally:
            self._player.shutdown()

    def shutdown(self):
        with self._condition:
            self._generation += 1
            self._desired = None
            self._closing = True
            self._condition.notify_all()
        if threading.current_thread() is not self._thread:
            self._thread.join(timeout=3)
