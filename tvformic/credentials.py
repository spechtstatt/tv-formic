"""Owner-only local storage for provider credentials entered by an operator."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import stat


def _credential_path() -> Path:
    state_home = os.environ.get('XDG_STATE_HOME')
    base = Path(state_home) if state_home else Path.home() / '.local/state'
    return base / 'tv-formic' / 'provider-credentials.json'


def _read_all(path: Path) -> dict:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
            stat.S_IMODE(info.st_mode) & 0o077):
        raise PermissionError('Provider credential file is not private to this user')
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError('Provider credential file is invalid') from None
    if not isinstance(value, dict):
        raise ValueError('Provider credential file is invalid')
    return value


def load_magenta() -> tuple[str, str] | None:
    value = _read_all(_credential_path()).get('magenta')
    if value is None:
        return None
    if (not isinstance(value, dict) or not isinstance(value.get('username'), str) or
            not value['username'] or not isinstance(value.get('password'), str) or
            not value['password']):
        raise ValueError('Stored Magenta credentials are invalid')
    return value['username'], value['password']


def save_magenta(username: str, password: str) -> None:
    if (not isinstance(username, str) or not username.strip() or
            not isinstance(password, str) or not password):
        raise ValueError('Magenta credentials are invalid')
    path = _credential_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    value = _read_all(path)
    value['magenta'] = {'username': username, 'password': password}
    temporary = path.with_name(f'.{path.name}-{secrets.token_hex(8)}')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(value, handle, ensure_ascii=False)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def forget_magenta() -> bool:
    path = _credential_path()
    value = _read_all(path)
    if 'magenta' not in value:
        return False
    del value['magenta']
    if not value:
        path.unlink()
        return True
    temporary = path.with_name(f'.{path.name}-{secrets.token_hex(8)}')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(value, handle, ensure_ascii=False)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    return True
