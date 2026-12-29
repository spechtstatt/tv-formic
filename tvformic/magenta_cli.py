"""SSH-friendly Magenta sign-in commands for a running tv-formic session."""
from __future__ import annotations

import getpass
import http.client
import json
import os
import sys

from .control import read_control_token
from .credentials import forget_magenta, load_magenta, save_magenta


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
        response_body = response.read(4096)
        if response.status != 200:
            message = 'tv-formic could not complete the Magenta browser action'
            try:
                error = json.loads(response_body).get('error')
            except (json.JSONDecodeError, UnicodeDecodeError, AttributeError):
                error = None
            if isinstance(error, str) and 0 < len(error) <= 200:
                message = error
            raise RuntimeError(message)
    except (OSError, http.client.HTTPException, TimeoutError):
        raise RuntimeError('tv-formic is not running or Firefox is unavailable') from None
    finally:
        connection.close()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ['credentials', 'set']:
        if not sys.stdin.isatty():
            print('Magenta credential setup requires an interactive SSH terminal.', file=sys.stderr)
            return 2
        username = None
        password = None
        try:
            username = input('Mein Magenta username: ').strip()
            password = getpass.getpass('Mein Magenta password: ')
            if not username or not password:
                print('Username and password are required.', file=sys.stderr)
                return 2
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
        print('Magenta credentials stored locally with owner-only file permissions.')
        print('To start the visible Magenta sign-in flow, run: tvf magenta login')
        return 0
    if args == ['login']:
        username = None
        password = None
        try:
            credentials = load_magenta()
            if credentials is None:
                print('No stored Magenta credentials. Run `tvf magenta credentials set` first.',
                      file=sys.stderr)
                return 1
            username, password = credentials
            _post('/api/magenta/login', {'username': username, 'password': password})
        except (OSError, ValueError, PermissionError, RuntimeError) as exc:
            print(str(exc), file=sys.stderr)
            return 1
        finally:
            username = None
            password = None
        print('Stored credentials submitted to the official Magenta page in Firefox.')
        print('Firefox returned to the dashboard. Select a Magenta channel to check access.')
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
    print('Usage: tvf magenta {credentials set|login|home|forget}', file=sys.stderr)
    return 2
