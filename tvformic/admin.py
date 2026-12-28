"""Authenticated loopback client for explicit tv-formic administration actions."""
from __future__ import annotations

import http.client
import json
import os

from .control import read_control_token


class AdminError(RuntimeError):
    """An administration request could not be completed safely."""


def request(method: str, path: str, payload: dict | None = None, *, port: int | None = None,
            timeout: float = 5.0):
    if port is None:
        try:
            port = int(os.environ.get('TVFORMIC_PORT', '8765'))
        except ValueError:
            raise AdminError('TVFORMIC_PORT must be a valid port') from None
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise AdminError('TV-formic port must be between 1 and 65535')
    try:
        token = read_control_token()
    except (OSError, PermissionError, UnicodeError) as exc:
        raise AdminError('The private tv-formic control token is unavailable or invalid') from exc
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode('utf-8')
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        connection.request(method, path, body=body, headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
            'Host': f'127.0.0.1:{port}',
            'Connection': 'close',
        })
        response = connection.getresponse()
        raw = response.read(65536)
        if response.status != 200:
            try:
                message = json.loads(raw).get('error')
            except (json.JSONDecodeError, AttributeError):
                message = None
            raise AdminError(message or 'tv-formic rejected the administration request')
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            raise AdminError('tv-formic returned an invalid response') from None
    except (OSError, http.client.HTTPException, TimeoutError) as exc:
        raise AdminError('tv-formic is not responding on its local control interface') from exc
    finally:
        connection.close()
