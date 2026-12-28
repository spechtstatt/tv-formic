"""Select a player without letting the menu know provider details."""
from __future__ import annotations

from .playback import PlaybackStatus, Player
from .providers import ProviderError, ProviderRegistry, default_provider_registry


class DirectPlayerRouter:
    """Route configured MPV and official-browser sources without leaking UI details."""

    def __init__(self, mpv: Player, browser: Player | None = None, *,
                 providers: ProviderRegistry | None = None):
        self.players = {'mpv': mpv}
        if browser is not None:
            self.players['browser'] = browser
        self.mpv = mpv
        self.providers = providers or default_provider_registry()
        self._active = False
        self._accept_events = False
        self._generation = 0
        self._handler = None
        self._source = None
        self._active_player = None
        self._status = PlaybackStatus('stopped')

    def set_action_handler(self, handler):
        """Receive an action and run token; the controller validates the token."""
        self._handler = handler

    def add_player(self, engine: str, player: Player):
        """Register an optional engine after the dashboard URL is known."""
        self.players[engine] = player

    def magenta_login(self, username, password):
        """Use the already-running Firefox profile for Magenta sign-in."""
        browser = self.players.get('browser')
        login = getattr(browser, 'magenta_login', None)
        if not callable(login):
            raise RuntimeError('Firefox sign-in is unavailable')
        self.stop()
        self._generation += 1
        token = self._generation
        self._active = True
        self._accept_events = True
        self._active_player = browser
        setter = getattr(browser, 'set_action_handler', None)
        if setter:
            setter(lambda action: self._dispatch_action(action, token))
        try:
            return login(username, password)
        except Exception:
            self.stop()
            raise

    def open_provider_login(self, provider_name):
        """Open a registered provider's explicit login URL in Firefox."""
        browser = self.players.get('browser')
        operation = getattr(browser, 'open_provider_login', None)
        if not callable(operation):
            raise RuntimeError('Firefox sign-in is unavailable')
        url = self.providers.login_url(provider_name)
        self.stop()
        self._generation += 1
        token = self._generation
        self._active = True
        self._accept_events = True
        self._active_player = browser
        setter = getattr(browser, 'set_action_handler', None)
        if setter:
            setter(lambda action: self._dispatch_action(action, token))
        try:
            return operation(provider_name, url)
        except Exception:
            self.stop()
            raise

    def return_to_dashboard(self):
        browser = self.players.get('browser')
        return_to_dashboard = getattr(browser, 'return_to_dashboard', None)
        if callable(return_to_dashboard):
            return return_to_dashboard()
        return None

    def set_cancellation_check(self, checker):
        setter = getattr(self._active_player, 'set_cancellation_check', None)
        if setter:
            setter(checker)

    def cancel_input(self):
        cancel = getattr(self._active_player, 'cancel_input', None)
        if cancel:
            cancel()

    def is_current_event(self, token):
        return self._active and self._accept_events and token == self._generation

    def play(self, source: dict) -> None:
        self.stop()
        try:
            resolved_source = self.providers.resolve(source)
        except ProviderError:
            self._source = dict(source) if isinstance(source, dict) else None
            self._status = PlaybackStatus('unsupported', 'unsupported_source')
            return
        self._source = resolved_source
        engine = resolved_source.get('engine')
        selected = self.players.get(engine)
        if selected is None:
            self._status = PlaybackStatus('unsupported', 'unsupported_source')
            return
        self._generation += 1
        token = self._generation
        self._active = True
        self._accept_events = True
        self._active_player = selected
        setter = getattr(selected, 'set_action_handler', None)
        if setter:
            setter(lambda action: self._dispatch_action(action, token))
        selected.play(resolved_source)

    def _dispatch_action(self, action, token):
        if self.is_current_event(token) and self._handler is not None:
            self._handler(action, token)

    def stop(self) -> None:
        self._generation += 1
        self._accept_events = False
        if self._active:
            self._active_player.stop()
        self._active = False
        self._active_player = None
        self._status = PlaybackStatus('stopped')

    def status(self) -> PlaybackStatus:
        if not self._active:
            return self._status
        status = self._active_player.status()
        if status.state in ('unavailable', 'stopped', 'unsupported'):
            self._accept_events = False
        return status

    def retry(self) -> None:
        if self._source is not None:
            self.play(self._source)

    def shutdown(self):
        self.stop()
        for player in self.players.values():
            shutdown = getattr(player, 'shutdown', None)
            if shutdown:
                shutdown()
