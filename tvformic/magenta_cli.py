"""SSH-friendly Magenta sign-in commands for a running tv-formic session."""
from __future__ import annotations

import getpass
import http.client
import json
import os
import sys

from .control import read_control_token
from .credentials import forget_magenta, save_magenta


def _post(path, payload):
    try:
        port = int(os.environ.get('TVFORMIC_PORT', '8765'))
    except ValueError:
        raise ValueError('TVFORMIC_PORT must be a valid port') from None
    if not 1 <= port <= 65535:
        raise ValueError('TVFORMIC_PORT must be a valid port')
    token = read_control_token()
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=100)
    try:
        connection.request('POST', path, body=body, headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
            'Host': f'127.0.0.1:{port}',
            'Connection': 'close',
        })
        response = connection.getresponse()
        response.read(4096)
        if response.status != 200:
            raise RuntimeError('tv-formic could not complete the Magenta browser action')
    except (OSError, http.client.HTTPException, TimeoutError):
        raise RuntimeError('tv-formic is not running or Firefox is unavailable') from None
    finally:
        connection.close()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ['login']:
        if not sys.stdin.isatty():
            print('Magenta login requires an interactive SSH terminal.', file=sys.stderr)
            return 2
        username = None
        password = None
        try:
            username = input('Mein Magenta username: ').strip()
            password = getpass.getpass('Mein Magenta password: ')
            if not username or not password:
                print('Username and password are required.', file=sys.stderr)
                return 2
            _post('/api/magenta/login', {'username': username, 'password': password})
            save_magenta(username, password)
        except (EOFError, KeyboardInterrupt):
            print('\nMagenta sign-in cancelled.', file=sys.stderr)
            return 130
        except (OSError, ValueError, PermissionError, RuntimeError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        finally:
            password = None
            username = None
        print('Credentials submitted to the official Magenta page in Firefox.')
        print('Credentials saved locally with owner-only file permissions for automatic sign-in.')
        print('Finish any additional verification on screen. Firefox may offer a separate save-password prompt.')
        print('When ready, return to the dashboard with: tvf magenta home')
        return 0
    if args == ['forget']:
        try:
            removed = forget_magenta()
        except (OSError, ValueError, PermissionError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print('Stored Magenta credentials removed.' if removed else 'No stored Magenta credentials found.')
        return 0
    if args == ['home']:
        try:
            _post('/api/magenta/home', {})
        except (OSError, ValueError, PermissionError, RuntimeError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print('Firefox returned to the tv-formic dashboard.')
        return 0
    print('Usage: tvf magenta {login|home|forget}', file=sys.stderr)
    return 2
