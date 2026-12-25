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
    """Persist only the last selected channel ID, never playback credentials."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else default_state_path()

    def load_channel_id(self) -> str | None:
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return None
        if (isinstance(data, dict) and data.get('version') == 1 and
                isinstance(data.get('last_channel_id'), str)):
            return data['last_channel_id']
        return None

    def save_channel_id(self, channel_id: str) -> None:
        if not isinstance(channel_id, str) or not channel_id:
            raise ValueError('channel ID must be a non-empty string')
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, temporary_name = tempfile.mkstemp(prefix='.state-', dir=self.path.parent)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                json.dump({'version': 1, 'last_channel_id': channel_id}, handle)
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
