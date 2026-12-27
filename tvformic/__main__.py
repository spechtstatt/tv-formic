"""Run the TV dashboard in simulation or direct-stream mode."""
from __future__ import annotations

import argparse
import signal
from pathlib import Path
import sys
import webbrowser

from .config import load_config
from .controller import Controller
from .playback import SimulatedPlayer
from .server import make_server
from .state import StateStore
from .control import create_control_token, remove_control_token


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'magenta':
        from .magenta_cli import main as magenta_cli_main
        return magenta_cli_main(argv[1:])
    parser = argparse.ArgumentParser(description='tv-formic local dashboard')
    parser.add_argument('--config', type=Path, default=Path(__file__).resolve().parent.parent / 'config/channels.json')
    parser.add_argument('--port', type=int, default=8765, help='local HTTP port (default: 8765, 0 selects a free port)')
    parser.add_argument('--open', action='store_true', help='open the local dashboard in the default browser')
    parser.add_argument('--mode', choices=('simulation', 'direct'), default='simulation',
                        help='simulation (default) or Linux MPV/Firefox playback')
    parser.add_argument('--marionette-port', type=int, default=2828,
                        help='Firefox Marionette port for official browser providers')
    parser.add_argument('--magenta-mapping', type=Path,
                        help='local JSON file with Magenta player channel-number mappings')
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error('port must be between 0 and 65535')
    if not 1 <= args.marionette_port <= 65535:
        parser.error('marionette port must be between 1 and 65535')
    try:
        config = load_config(args.config)
        control_token = None
        if args.mode == 'direct':
            from .mpv import MPVPlayer
            from .routing import DirectPlayerRouter
            from .providers import default_provider_registry
            router = DirectPlayerRouter(
                MPVPlayer(),
                providers=default_provider_registry(
                    magenta_mapping_path=args.magenta_mapping),
            )
            from .async_player import AsyncPlayer
            player = AsyncPlayer(router)
            control_token = create_control_token()
        else:
            player = SimulatedPlayer()
        controller = Controller(config, player, mode=args.mode, state_store=StateStore())
        server = make_server(controller, args.port, args.config.resolve().parent / 'icons',
                             control_token=control_token)
    except (OSError, ValueError) as exc:
        if 'control_token' in locals() and control_token:
            remove_control_token()
        print(f'Could not start tv-formic: {exc}', file=sys.stderr)
        return 1
    url = f'http://127.0.0.1:{server.server_port}/'
    cursor_hider = None
    if args.mode == 'direct':
        from .browser import FirefoxPlayer
        from .cursor import CursorHider
        cursor_hider = CursorHider()
        cursor_hider.start()
        router.add_player('browser', FirefoxPlayer(
            dashboard_url=url, marionette_port=args.marionette_port))
        player.set_action_handler(controller.player_action)
    print(f'tv-formic {args.mode}: {url} (Ctrl+C to stop)', flush=True)
    if args.open:
        webbrowser.open(url)
    def stop_on_signal(_signum, _frame):
        raise KeyboardInterrupt

    previous_handler = signal.signal(signal.SIGTERM, stop_on_signal)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            controller.shutdown()
        finally:
            if cursor_hider is not None:
                cursor_hider.stop()
            server.server_close()
            if control_token:
                remove_control_token()
            signal.signal(signal.SIGTERM, previous_handler)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
