"""Player boundary and a deterministic, hardware-independent simulator."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol
import time


@dataclass(frozen=True)
class PlaybackStatus:
    state: str
    error: str | None = None


class Player(Protocol):
    def play(self, source: dict) -> None: ...
    def stop(self) -> None: ...
    def status(self) -> PlaybackStatus: ...
    def retry(self) -> None: ...


class SimulatedPlayer:
    """Simulate startup and failure without threads, hardware or network access."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic, delay: float = 0.3):
        self._clock = clock
        self._delay = delay
        self._source: dict | None = None
        self._status = PlaybackStatus("stopped")
        self._ready_at = 0.0

    def play(self, source: dict) -> None:
        self._source = dict(source)
        self._status = PlaybackStatus("loading")
        self._ready_at = self._clock() + self._delay

    def stop(self) -> None:
        self._source = None
        self._status = PlaybackStatus("stopped")

    def status(self) -> PlaybackStatus:
        if self._status.state == "loading" and self._clock() >= self._ready_at:
            if self._source and self._source.get("simulate") == "unavailable":
                self._status = PlaybackStatus("unavailable", "simulated_unavailable")
            else:
                self._status = PlaybackStatus("playing")
        return self._status

    def retry(self) -> None:
        if self._source is not None:
            self.play(self._source)
