"""Local-only development server for the simulated TV prototype."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from .i18n import translate

WEB = Path(__file__).with_name('web')
STATIC = {'/': ('index.html', 'text/html; charset=utf-8'),
          '/style.css': ('style.css', 'text/css; charset=utf-8'),
          '/app.js': ('app.js', 'text/javascript; charset=utf-8')}
STRING_KEYS = ('title', 'playing', 'available', 'unavailable', 'unknown', 'loading',
               'connecting', 'stale',
               'simulated', 'help_menu', 'help_playing', 'help_unavailable', 'connected', 'disconnected',
               'direct_mode', 'direct_playing', 'direct_available', 'unsupported', 'help_unsupported',
               'manual', 'browser_unavailable', 'help_manual', 'help_unknown', 'help_browser')


class Handler(BaseHTTPRequestHandler):
    controller = None
    icon_dir = None

    def _send(self, status, body, content_type):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), 'application/json; charset=utf-8')

    def _allowed_host(self):
        return self.headers.get('Host', '') in (f'127.0.0.1:{self.server.server_port}',
                                                f'localhost:{self.server.server_port}')

    def _state(self):
        state = self.controller.snapshot()
        state['strings'] = {key: translate(key, state['language']) for key in STRING_KEYS}
        return state

    def do_GET(self):
        if not self._allowed_host():
            return self._json(403, {'error': 'Invalid host'})
        path = urlsplit(self.path).path
        if path == '/api/state':
            return self._json(200, self._state())
        icon_match = re.fullmatch(r'/icons/([A-Za-z0-9][A-Za-z0-9._-]{0,127}\.(?:png|jpe?g|webp))', path, re.IGNORECASE)
        if icon_match and self.icon_dir is not None:
            candidate = (self.icon_dir / icon_match.group(1)).resolve()
            if candidate.parent != self.icon_dir.resolve():
                return self._json(404, {'error': 'Not found'})
            try:
                if candidate.stat().st_size > 2_000_000:
                    return self._json(404, {'error': 'Not found'})
                body = candidate.read_bytes()
            except OSError:
                return self._json(404, {'error': 'Not found'})
            media = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'webp': 'image/webp'}
            return self._send(200, body, media[candidate.suffix[1:].lower()])
        entry = STATIC.get(path)
        if not entry:
            return self._json(404, {'error': 'Not found'})
        try:
            body = (WEB / entry[0]).read_bytes()
        except OSError:
            return self._json(404, {'error': 'Not found'})
        return self._send(200, body, entry[1])

    def do_POST(self):
        if not self._allowed_host():
            return self._json(403, {'error': 'Invalid host'})
        origin = self.headers.get('Origin')
        if origin and origin not in (f'http://127.0.0.1:{self.server.server_port}',
                                     f'http://localhost:{self.server.server_port}'):
            return self._json(403, {'error': 'Invalid origin'})
        if urlsplit(self.path).path != '/api/action':
            return self._json(404, {'error': 'Not found'})
        if self.headers.get_content_type() != 'application/json':
            return self._json(415, {'error': 'Expected JSON'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 4096:
                raise ValueError('Invalid request size')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict) or not isinstance(data.get('action'), str):
                raise ValueError('Invalid action')
            columns = data.get('columns', 1)
            if isinstance(columns, bool) or not isinstance(columns, int) or not 1 <= columns <= 10:
                raise ValueError('Invalid column count')
            self.controller.action(data['action'], columns)
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return self._json(400, {'error': 'Invalid request'})
        return self._json(200, self._state())

    def log_message(self, format, *args):
        pass


def make_server(controller, port=8765, icon_dir=None):
    handler = type('BoundHandler', (Handler,), {'controller': controller,
                                               'icon_dir': Path(icon_dir) if icon_dir else None})
    server = ThreadingHTTPServer(('127.0.0.1', port), handler)
    server.daemon_threads = True
    return server
