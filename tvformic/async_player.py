"""Serialize slow player work outside the controller's input path."""
from __future__ import annotations

import logging
import threading
from collections import deque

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
        self._commands = deque()
        self._closing = False
        self._thread = threading.Thread(target=self._run, name='tvformic-player', daemon=True)
        self._player.set_action_handler(self._forward)
        self._thread.start()

    def set_action_handler(self, handler):
        self._handler = handler

    def _forward(self, action, token):
        with self._condition:
            generation = self._generation
            active = ((self._desired is not None and self._running_generation == generation) or
                      (self._status.state == 'manual' and
                       self._running_generation == generation))
        if active and self._player.is_current_event(token) and self._handler:
            self._handler(action, generation)

    def is_current_event(self, token):
        with self._condition:
            active = self._desired is not None or self._status.state == 'manual'
            return not self._closing and active and token == self._generation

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

    def magenta_login(self, username, password):
        """Run the browser login operation on the serialized player thread."""
        completed = threading.Event()
        command = {'username': username, 'password': password,
                   'completed': completed, 'result': None, 'error': None}
        with self._condition:
            if self._closing:
                raise RuntimeError('tv-formic is shutting down')
            self._generation += 1
            self._desired = None
            self._status = PlaybackStatus('stopped')
            self._commands.append(command)
            self._condition.notify_all()
        if not completed.wait(90):
            # The worker may still be using these strings. Do not report a
            # false failure as success; the browser remains visible for recovery.
            raise TimeoutError('Magenta sign-in operation did not finish in time')
        if command['error'] is not None:
            raise RuntimeError('Magenta sign-in could not be completed') from command['error']
        return command['result']

    def open_provider_login(self, provider_name):
        """Queue an explicit provider login page without collecting credentials."""
        completed = threading.Event()
        command = {'operation': 'provider_login', 'provider': provider_name,
                   'completed': completed, 'result': None, 'error': None}
        with self._condition:
            if self._closing:
                raise RuntimeError('tv-formic is shutting down')
            self._generation += 1
            self._desired = None
            self._status = PlaybackStatus('stopped')
            self._commands.append(command)
            self._condition.notify_all()
        if not completed.wait(30):
            raise TimeoutError('provider login page did not open in time')
        if command['error'] is not None:
            raise RuntimeError('provider login page could not be opened') from command['error']
        return command['result']

    def return_to_dashboard(self):
        """Close any provider window and focus the retained dashboard tab."""
        completed = threading.Event()
        command = {'operation': 'return_to_dashboard', 'completed': completed,
                   'result': None, 'error': None}
        with self._condition:
            if self._closing:
                raise RuntimeError('tv-formic is shutting down')
            self._commands.append(command)
            self._condition.notify_all()
        if not completed.wait(15):
            raise TimeoutError('could not return Firefox to the dashboard')
        if command['error'] is not None:
            raise RuntimeError('could not return Firefox to the dashboard') from command['error']
        return command['result']

    def _run(self):
        applied = -1
        try:
            while True:
                with self._condition:
                    if self._closing:
                        break
                    command = self._commands.popleft() if self._commands else None
                    generation = self._generation
                    desired = self._desired
                if command is not None:
                    try:
                        if command.get('operation') == 'return_to_dashboard':
                            command['result'] = self._player.return_to_dashboard()
                        elif command.get('operation') == 'provider_login':
                            command['result'] = self._player.open_provider_login(
                                command['provider'])
                        else:
                            operation = getattr(self._player, 'magenta_login')
                            command['result'] = operation(
                                command['username'], command['password'])
                    except Exception as exc:
                        command['error'] = exc
                    finally:
                        command.pop('password', None)
                        command.pop('username', None)
                        command['completed'].set()
                    if (command['error'] is None and
                            command.get('operation') in ('provider_login', None)):
                        # The browser now owns the visible manual sign-in page.
                        # Keep it alive while leaving the normal playback poll
                        # idle until the user explicitly returns to the menu.
                        with self._condition:
                            applied = self._generation
                            self._running_generation = self._generation
                            self._status = PlaybackStatus(
                                'manual', 'explicit_provider_login'
                                if command.get('operation') == 'provider_login' else
                                'provider_access_required')
                    continue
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
