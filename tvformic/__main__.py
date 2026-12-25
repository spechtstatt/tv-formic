"""Run the simulated TV dashboard on the local machine."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import webbrowser

from .config import load_config
from .controller import Controller
from .playback import SimulatedPlayer
from .server import make_server


def main(argv=None):
    parser = argparse.ArgumentParser(description='tv-formic local dashboard (simulated playback only)')
    parser.add_argument('--config', type=Path, default=Path(__file__).resolve().parent.parent / 'config/channels.json')
    parser.add_argument('--port', type=int, default=8765, help='local HTTP port (default: 8765, 0 selects a free port)')
    parser.add_argument('--open', action='store_true', help='open the local dashboard in the default browser')
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error('port must be between 0 and 65535')
    try:
        config = load_config(args.config)
        controller = Controller(config, SimulatedPlayer())
        server = make_server(controller, args.port, args.config.resolve().parent / 'icons')
    except (OSError, ValueError) as exc:
        print(f'Could not start tv-formic: {exc}', file=sys.stderr)
        return 1
    url = f'http://127.0.0.1:{server.server_port}/'
    print(f'tv-formic simulation: {url} (Ctrl+C to stop)', flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
