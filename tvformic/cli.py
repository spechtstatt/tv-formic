"""Administrative command line for a running tv-formic installation."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from .admin import AdminError, request
from .config import default_config_path, load_config


def _default_config() -> Path:
    return default_config_path()


def _unit_name() -> str:
    value = os.environ.get('TVFORMIC_SERVICE', 'tv-formic.service')
    if not re.fullmatch(r'[A-Za-z0-9_.@:-]+', value):
        raise ValueError('TVFORMIC_SERVICE is not a valid systemd unit name')
    return value


def _duration(seconds: float) -> str:
    remaining = max(0, int(seconds))
    hours, remainder = divmod(remaining, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f'{hours}h {minutes}m'
    if minutes:
        return f'{minutes}m {secs}s'
    return f'{secs}s'


def _emit(data, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))


def _systemctl(args: list[str], *, capture=True):
    if sys.platform != 'linux' or shutil.which('systemctl') is None:
        raise AdminError('systemd service commands are available only on Linux hosts using systemd')
    try:
        return subprocess.run(['systemctl', *args], check=False, text=True,
                              capture_output=capture, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        raise AdminError('Could not communicate with systemd') from None


def _status(as_json: bool) -> int:
    state = request('GET', '/api/admin/status')
    if as_json:
        _emit(state, True)
    else:
        print(f"tv-formic: responding ({state.get('mode', 'unknown')} mode)")
        print(f"view: {state.get('view', 'unknown')}; playback: {state.get('playback_state', 'unknown')}")
        if state.get('provider_login_active'):
            print('provider login: explicitly opened in Firefox')
        elif state.get('playback_error') == 'provider_access_required':
            print('provider: sign-in may be required; use tvf magenta login or tvf provider login <name>')
        for channel in state.get('channels', []):
            if channel.get('status') == 'unavailable':
                state_name = 'needs attention' if channel.get('needs_attention') else 'temporarily unavailable'
                print(f"channel {channel.get('id')}: {state_name}")
    return 0


def _channels_status(as_json: bool) -> int:
    state = request('GET', '/api/admin/status')
    now = time.time()
    rows = []
    for channel in state.get('channels', []):
        retry_after = channel.get('retry_after')
        rows.append({
            'id': channel.get('id'),
            'name': channel.get('name'),
            'state': ('needs_attention' if channel.get('needs_attention') else
                      'temporarily_unavailable' if channel.get('status') == 'unavailable' else
                      channel.get('status', 'unknown')),
            'reason': channel.get('status_reason'),
            'consecutive_failures': channel.get('failure_count', 0),
            'retry_after': retry_after,
            'retry_in_seconds': (max(0, int(retry_after - now))
                                 if isinstance(retry_after, (int, float)) else None),
        })
    if as_json:
        _emit({'channels': rows}, True)
    else:
        print(f"{'ID':<18} {'STATE':<24} {'FAILURES':<8} {'RETRY IN':<10} REASON")
        for row in rows:
            retry = _duration(row['retry_in_seconds']) if row['retry_in_seconds'] is not None else '—'
            print(f"{row['id']:<18} {row['state']:<24} {row['consecutive_failures']:<8} "
                  f"{retry:<10} {row['reason'] or '—'}")
    return 0


def _doctor(as_json: bool, config_path: Path) -> int:
    checks = []
    try:
        config = load_config(config_path)
        checks.append({'name': 'configuration', 'status': 'ok',
                       'detail': f'{len(config.channels)} channels loaded'})
    except (OSError, ValueError) as exc:
        checks.append({'name': 'configuration', 'status': 'error', 'detail': str(exc)})
    if sys.platform == 'linux' and shutil.which('systemctl'):
        try:
            unit = _unit_name()
            result = _systemctl(['is-active', '--quiet', unit])
            active = result.returncode == 0
            checks.append({'name': 'service', 'status': 'ok' if active else 'warning',
                           'detail': f'{unit} is ' + ('active' if active else 'not active')})
        except (AdminError, ValueError) as exc:
            checks.append({'name': 'service', 'status': 'warning', 'detail': str(exc)})
    else:
        checks.append({'name': 'service', 'status': 'unavailable',
                       'detail': 'systemd checks are not available on this host'})
    for executable in ('firefox', 'mpv'):
        found = shutil.which(executable) is not None
        checks.append({'name': executable, 'status': 'ok' if found else 'warning',
                       'detail': 'found on PATH' if found else 'not found on PATH'})
    try:
        state = request('GET', '/api/admin/status')
        checks.append({'name': 'control interface', 'status': 'ok',
                       'detail': f"responding; playback is {state.get('playback_state', 'unknown')}",
                       'provider_login_active': bool(state.get('provider_login_active'))})
    except AdminError as exc:
        checks.append({'name': 'control interface', 'status': 'warning', 'detail': str(exc)})
    result = {'checks': checks, 'healthy': all(c['status'] == 'ok' for c in checks)}
    if as_json:
        _emit(result, True)
    else:
        for check in checks:
            print(f"[{check['status'].upper()}] {check['name']}: {check['detail']}")
        print('doctor: ' + ('no issues found' if result['healthy'] else 'review the checks above'))
    return 0 if result['healthy'] else 1


_SENSITIVE_QUERY = re.compile(
    r'([?&](?:token|access_token|auth|password|key|secret|cookie|session)=)[^&\s]+',
    re.IGNORECASE)
_URL_CREDENTIALS = re.compile(r'(https?://)[^/@\s:]+:[^/@\s]+@', re.IGNORECASE)
_SENSITIVE_ASSIGNMENT = re.compile(
    r'\b(password|token|secret|authorization|cookie|session(?:_id)?|api[_-]?key)'
    r'\s*[:=]\s*[^\r\n,;]+', re.IGNORECASE)


def _redact_log_line(line: str) -> str:
    line = _URL_CREDENTIALS.sub(r'\1<redacted>@', line)
    line = _SENSITIVE_QUERY.sub(r'\1<redacted>', line)
    return _SENSITIVE_ASSIGNMENT.sub(r'\1=<redacted>', line)


def _logs(follow: bool, lines: int, since: str) -> int:
    unit = _unit_name()
    command = ['journalctl', '-u', unit, '--no-pager', '-n', str(lines), '--since', since]
    if follow:
        command.append('--follow')
    if sys.platform != 'linux' or shutil.which('journalctl') is None:
        raise AdminError('journalctl is available only on Linux hosts using systemd')
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, encoding='utf-8', errors='replace')
    except OSError:
        raise AdminError('Could not read the tv-formic journal') from None
    try:
        assert process.stdout is not None
        for line in process.stdout:
            print(_redact_log_line(line.rstrip('\n')))
        return process.wait()
    except KeyboardInterrupt:
        process.terminate()
        process.wait(timeout=5)
        return 130
    finally:
        if process.poll() is None:
            process.terminate()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='tvf', description='Administer a tv-formic TV session over SSH')
    commands = parser.add_subparsers(dest='command', required=True)
    status = commands.add_parser('status', help='show the current service and playback state')
    status.add_argument('--json', action='store_true')
    doctor = commands.add_parser('doctor', help='run read-only local diagnostics')
    doctor.add_argument('--json', action='store_true')
    doctor.add_argument('--config', type=Path, default=_default_config())
    channels = commands.add_parser('channels', help='inspect channel state')
    channel_commands = channels.add_subparsers(dest='channels_command', required=True)
    channel_status = channel_commands.add_parser('status', help='list channel state and cooldowns')
    channel_status.add_argument('--json', action='store_true')
    channel = commands.add_parser('channel', help='operate on one channel')
    channel_commands = channel.add_subparsers(dest='channel_command', required=True)
    retry = channel_commands.add_parser('retry', help='explicitly retry a channel')
    retry.add_argument('channel_id')
    playback = commands.add_parser('playback', help='recover the visible TV session')
    playback_commands = playback.add_subparsers(dest='playback_command', required=True)
    playback_commands.add_parser('recover', help='stop stuck playback and return to dashboard')
    provider = commands.add_parser('provider', help='start provider-specific flows')
    provider_commands = provider.add_subparsers(dest='provider_command', required=True)
    login = provider_commands.add_parser('login', help='explicitly open a provider sign-in page')
    login.add_argument('provider_name')
    magenta = commands.add_parser('magenta', help='manage Magenta sign-in credentials and session')
    magenta_commands = magenta.add_subparsers(dest='magenta_command', required=True)
    magenta_commands.add_parser('login', help='submit stored credentials to the official login page')
    magenta_commands.add_parser('home', help='return Firefox to the tv-formic dashboard')
    magenta_commands.add_parser('forget', help='remove locally stored Magenta credentials')
    credentials = magenta_commands.add_parser('credentials', help='manage stored Magenta credentials')
    credentials_commands = credentials.add_subparsers(dest='credentials_command', required=True)
    credentials_commands.add_parser('set', help='prompt for and store credentials without logging in')
    configuration = commands.add_parser('config', help='validate local configuration')
    config_commands = configuration.add_subparsers(dest='config_command', required=True)
    validate = config_commands.add_parser('validate', help='check channel configuration and mappings')
    validate.add_argument('--config', type=Path, default=_default_config())
    validate.add_argument('--magenta-mapping', type=Path)
    service = commands.add_parser('service', help='manage the systemd TV session service')
    service_commands = service.add_subparsers(dest='service_command', required=True)
    for name in ('status', 'start', 'stop', 'restart'):
        service_commands.add_parser(name)
    logs = commands.add_parser('logs', help='show redacted tv-formic journal output')
    logs.add_argument('--follow', action='store_true')
    logs.add_argument('--lines', type=int, default=100)
    logs.add_argument('--since', default='15 minutes ago')
    return parser


def main(argv=None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == 'status':
            return _status(args.json)
        if args.command == 'doctor':
            return _doctor(args.json, args.config)
        if args.command == 'channels':
            return _channels_status(args.json)
        if args.command == 'channel':
            state = request('POST', '/api/admin/channel/retry', {'channel_id': args.channel_id})
            print(f"Retry started for {args.channel_id}; check `tvf channels status` for the result.")
            return 0
        if args.command == 'playback':
            request('POST', '/api/admin/playback/recover', {}, timeout=20)
            print('Returned tv-formic to the dashboard.')
            return 0
        if args.command == 'provider':
            request('POST', '/api/admin/provider/login', {'provider': args.provider_name}, timeout=40)
            print(f"Firefox is showing the {args.provider_name} sign-in page. "
                  'Complete sign-in or verification there; run `tvf playback recover` when done.')
            return 0
        if args.command == 'magenta':
            from .magenta_cli import main as magenta_cli_main
            command = [args.magenta_command]
            if args.magenta_command == 'credentials':
                command.append(args.credentials_command)
            return magenta_cli_main(command)
        if args.command == 'config':
            config = load_config(args.config)
            mapping = args.magenta_mapping or (
                Path(os.environ['TVFORMIC_MAGENTA_MAPPING'])
                if os.environ.get('TVFORMIC_MAGENTA_MAPPING') else None)
            if mapping is None:
                for candidate in (args.config.parent / 'magenta-channels.json',
                                  args.config.parent / 'magenta-channels.experimental.json'):
                    if candidate.is_file():
                        mapping = candidate
                        break
            if mapping is not None:
                from .magenta import MagentaProvider
                MagentaProvider.from_json(mapping)
            from .providers import default_provider_registry
            registry = default_provider_registry(magenta_mapping_path=mapping)
            problems = []
            for channel in config.channels:
                try:
                    registry.resolve(channel.source)
                except ValueError as exc:
                    problems.append(f"{channel.id}: {exc}")
            if problems:
                raise ValueError('Provider configuration is invalid: ' + '; '.join(problems))
            print(f'Configuration valid: {len(config.channels)} channels, language {config.language}.')
            return 0
        if args.command == 'service':
            unit = _unit_name()
            result = _systemctl([args.service_command, unit])
            output = (result.stdout or result.stderr).strip()
            if output:
                print(output)
            if result.returncode and args.service_command in ('start', 'stop', 'restart'):
                print('Service control may require administrator privileges.', file=sys.stderr)
            return result.returncode
        if args.command == 'logs':
            if args.lines < 1 or args.lines > 10000:
                parser.error('--lines must be between 1 and 10000')
            return _logs(args.follow, args.lines, args.since)
    except (AdminError, OSError, ValueError) as exc:
        print(f'tvf: {exc}', file=sys.stderr)
        return 1
    return 2
