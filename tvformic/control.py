"""Owner-only local control token for interactive administration commands."""
from __future__ import annotations

import os
from pathlib import Path
import secrets
import stat


def control_token_path(environ=None) -> Path:
    env = os.environ if environ is None else environ
    root = env.get('XDG_STATE_HOME')
    base = Path(root) if root else Path.home() / '.local/state'
    return base / 'tv-formic/control.token'


def create_control_token(path: str | Path | None = None) -> str:
    """Create a fresh owner-only token, replacing a stale token atomically."""
    target = Path(path) if path is not None else control_token_path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(target.parent, 0o700)
    token = secrets.token_urlsafe(32)
    temporary = target.with_name(f'.{target.name}-{secrets.token_hex(8)}')
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='ascii') as handle:
            handle.write(token)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        os.chmod(target, 0o600)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    return token


def remove_control_token(path: str | Path | None = None) -> None:
    target = Path(path) if path is not None else control_token_path()
    try:
        target.unlink()
    except FileNotFoundError:
        pass


def read_control_token(path: str | Path | None = None) -> str:
    target = Path(path) if path is not None else control_token_path()
    info = target.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError('tv-formic control token is not private to this user')
    token = target.read_text(encoding='ascii').strip()
    if len(token) < 40:
        raise PermissionError('tv-formic control token is invalid')
    return token
