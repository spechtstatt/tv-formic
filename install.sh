#!/bin/sh
set -eu

usage() {
    cat <<'EOF'
Usage: ./install.sh <check|install|uninstall> [options]

Ubuntu Server only. Run check first. Installation requires root privileges.

Options:
  --user NAME          Existing unprivileged graphical-session user (required for install)
  --tty N              Virtual terminal number (default: 7)
  --enable-service     Enable and start the TV session after installation
  --dry-run            Print planned changes for install or uninstall
EOF
}

ACTION=${1:-}
[ -n "$ACTION" ] || { usage >&2; exit 2; }
shift
USER_NAME=
TTY_NUMBER=7
ENABLE_SERVICE=0
DRY_RUN=0
while [ "$#" -gt 0 ]; do
    case "$1" in
        --user) [ "$#" -ge 2 ] || { echo '--user needs a value' >&2; exit 2; }; USER_NAME=$2; shift 2 ;;
        --tty) [ "$#" -ge 2 ] || { echo '--tty needs a value' >&2; exit 2; }; TTY_NUMBER=$2; shift 2 ;;
        --enable-service) ENABLE_SERVICE=1; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

case "$ACTION" in check|install|uninstall) ;; *) usage >&2; exit 2 ;; esac
if [ ! -r /etc/os-release ]; then
    echo 'Cannot identify the operating system: /etc/os-release is missing.' >&2
    exit 1
fi
. /etc/os-release
if [ "${ID:-}" != ubuntu ]; then
    echo "Unsupported distribution '${ID:-unknown}'. This installer currently supports Ubuntu only." >&2
    exit 1
fi
if [ "$ACTION" = check ]; then
    printf 'Supported distribution: %s %s\n' "$PRETTY_NAME" "${VERSION_ID:-}"
    command -v systemctl >/dev/null 2>&1 || { echo 'systemctl is missing.' >&2; exit 1; }
    command -v apt-get >/dev/null 2>&1 || { echo 'apt-get is missing.' >&2; exit 1; }
    echo 'Preflight passed. Run ./install.sh install --user <existing-user> after reviewing docs/setup/ubuntu-server.md.'
    exit 0
fi

if [ "$(id -u)" -ne 0 ] && [ "$DRY_RUN" -ne 1 ]; then
    echo 'install and uninstall require root privileges.' >&2
    exit 1
fi
set -- "$ACTION" --user "$USER_NAME" --tty "$TTY_NUMBER"
[ "$ENABLE_SERVICE" -eq 0 ] || set -- "$@" --enable-service
[ "$DRY_RUN" -eq 0 ] || set -- "$@" --dry-run
exec "$(dirname "$0")/scripts/installers/ubuntu.sh" "$@"
