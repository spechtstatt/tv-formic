"""Small, private persistence for non-sensitive application state."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile


def default_state_path(environ=None) -> Path:
    env = os.environ if environ is None else environ
    root = env.get('XDG_STATE_HOME')
    return Path(root) / 'tv-formic/state.json' if root else Path.home() / '.local/state/tv-formic/state.json'


class StateStore:
    """Persist private UI state and temporary channel failures, never credentials."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else default_state_path()

    def load_channel_id(self) -> str | None:
        data = self._read()
        value = data.get('last_channel_id')
        return value if isinstance(value, str) and value else None

    def load_unavailable_since(self) -> dict[str, float]:
        data = self._read()
        values = data.get('unavailable_since', {})
        if not isinstance(values, dict):
            return {}
        result = {}
        for channel_id, timestamp in values.items():
            if (isinstance(channel_id, str) and channel_id and
                    isinstance(timestamp, (int, float)) and not isinstance(timestamp, bool)):
                result[channel_id] = float(timestamp)
        return result

    def save_channel_id(self, channel_id: str) -> None:
        if not isinstance(channel_id, str) or not channel_id:
            raise ValueError('channel ID must be a non-empty string')
        data = self._read()
        data['last_channel_id'] = channel_id
        self._write(data)

    def save_unavailable_since(self, values: dict[str, float]) -> None:
        clean = {}
        for channel_id, timestamp in values.items():
            if (isinstance(channel_id, str) and channel_id and
                    isinstance(timestamp, (int, float)) and not isinstance(timestamp, bool)):
                clean[channel_id] = float(timestamp)
        data = self._read()
        data['unavailable_since'] = clean
        self._write(data)

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return {}
        if isinstance(data, dict) and data.get('version') in (1, 2):
            return data
        return {}

    def _write(self, data: dict) -> None:
        payload = {
            'version': 2,
            'last_channel_id': data.get('last_channel_id'),
            'unavailable_since': data.get('unavailable_since', {}),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, temporary_name = tempfile.mkstemp(prefix='.state-', dir=self.path.parent)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                json.dump(payload, handle)
                handle.write('\n')
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, self.path)
        except BaseException:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
            raise
