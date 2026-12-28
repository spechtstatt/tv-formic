#!/bin/sh
set -eu

ACTION=$1
shift
. /etc/os-release
if [ "${ID:-}" != ubuntu ]; then
    echo "Unsupported distribution '${ID:-unknown}'." >&2
    exit 1
fi
case "${VERSION_ID:-}" in
    22.04|24.04|26.04|26.10) ;;
    *) echo "Unsupported Ubuntu version '${VERSION_ID:-unknown}'. Supported releases: 22.04, 24.04, 26.04 and 26.10." >&2; exit 1 ;;
esac
USER_NAME=
TTY_NUMBER=7
ENABLE_SERVICE=0
DRY_RUN=0
while [ "$#" -gt 0 ]; do
    case "$1" in
        --user) USER_NAME=$2; shift 2 ;;
        --tty) TTY_NUMBER=$2; shift 2 ;;
        --enable-service) ENABLE_SERVICE=1; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done
case "$TTY_NUMBER" in ''|*[!0-9]*) echo 'TTY must be a positive number.' >&2; exit 2 ;; esac
[ "$TTY_NUMBER" -gt 0 ] || { echo 'TTY must be a positive number.' >&2; exit 2; }
ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
APP_ROOT=/opt/tv-formic
UNIT=/etc/systemd/system/tv-formic.service
CLI_LINK=/usr/local/bin/tvf

run() {
    if [ "$DRY_RUN" -eq 1 ]; then
        printf '+'
        printf ' %s' "$@"
        printf '\n'
    else
        "$@"
    fi
}

install_from_checkout() {
    PIP_PATH=$1
    REINSTALL=${2:-no}
    (
        set -eu
        STAGE=$(mktemp -d /tmp/tv-formic-package.XXXXXX)
        trap 'rm -rf "$STAGE"' EXIT HUP INT TERM
        STAGED_ROOT="$STAGE/source"
        mkdir -p "$STAGED_ROOT"
        cp -a "$ROOT"/. "$STAGED_ROOT"/
        rm -rf "$STAGED_ROOT/.git" "$STAGED_ROOT/build"
        find "$STAGED_ROOT" -maxdepth 1 -type d -name '*.egg-info' -exec rm -rf {} +
        if [ "$REINSTALL" = yes ]; then
            "$PIP_PATH" install --no-deps --force-reinstall "$STAGED_ROOT"
        else
            "$PIP_PATH" install --no-deps "$STAGED_ROOT"
        fi
    )
}

check_cli_link() {
    if [ -e "$CLI_LINK" ] || [ -L "$CLI_LINK" ]; then
        if [ ! -L "$CLI_LINK" ] || [ "$(readlink "$CLI_LINK")" != "$APP_ROOT/venv/bin/tvf" ]; then
            echo "$CLI_LINK already exists and does not point to this tv-formic installation; leaving it untouched." >&2
            return 1
        fi
    fi
}

install_cli_link() {
    check_cli_link
    install -d -o root -g root -m 0755 /usr/local/bin
    if [ ! -L "$CLI_LINK" ]; then
        ln -s "$APP_ROOT/venv/bin/tvf" "$CLI_LINK"
    fi
}

if [ "$ACTION" = check ]; then
    printf 'Supported distribution: %s %s\n' "$PRETTY_NAME" "${VERSION_ID:-}"
    for executable in systemctl apt-get dpkg-query; do
        if command -v "$executable" >/dev/null 2>&1; then
            printf '[ok] %s is available\n' "$executable"
        else
            printf '[missing] %s\n' "$executable"
        fi
    done
    if [ "$(id -u)" -eq 0 ]; then
        echo 'Privilege: root is available for installation.'
    else
        echo 'Privilege: installation requires sudo/root.'
    fi
    echo 'Planned changes: install listed APT packages; create /opt/tv-formic; initialize /etc/tv-formic only when absent; link tvf in /usr/local/bin; install a disabled systemd TV session.'
    echo 'APT packages: python3 python3-venv python3-pip xorg xinit openbox firefox mpv x11-xserver-utils curl.'
    echo 'Preflight complete. Review docs/setup/ubuntu-server.md, then run install with an existing unprivileged user.'
    exit 0
fi
if [ "$ACTION" = update ]; then
    if [ ! -x "$APP_ROOT/venv/bin/pip" ]; then
        echo "No tv-formic installation found at $APP_ROOT; run install first." >&2
        exit 1
    fi
    check_cli_link
    echo "Update tv-formic in $APP_ROOT from $ROOT. No APT packages or /etc/tv-formic configuration will be changed."
    if [ "$DRY_RUN" -eq 1 ]; then
        printf '+ stage a clean copy of %s under /tmp\n' "$ROOT"
        printf '+ %s install --no-deps --force-reinstall <staged-checkout>\n' "$APP_ROOT/venv/bin/pip"
        printf '+ refresh %s/tools/futro-test-lab session helpers\n' "$APP_ROOT"
        printf '+ link %s to %s/venv/bin/tvf\n' "$CLI_LINK" "$APP_ROOT"
        printf '+ restart tv-formic.service only if it is active\n'
        exit 0
    fi

    install_from_checkout "$APP_ROOT/venv/bin/pip" yes
    install_cli_link
    install -d -o root -g root -m 0755 "$APP_ROOT/tools/futro-test-lab"
    install -o root -g root -m 0755 "$ROOT/tools/futro-test-lab/session.sh" "$APP_ROOT/tools/futro-test-lab/session.sh"
    install -o root -g root -m 0644 "$ROOT/tools/futro-test-lab/display.py" "$APP_ROOT/tools/futro-test-lab/display.py"
    if systemctl is-active --quiet tv-formic.service; then
        systemctl restart tv-formic.service
        echo 'Updated tv-formic and restarted the active TV service.'
    else
        echo 'Updated tv-formic. The TV service was not running and was left stopped.'
    fi
    exit 0
fi
if [ "$ACTION" = uninstall ]; then
    echo 'Uninstall removes the tv-formic service and /opt/tv-formic only.'
    echo 'Configuration under /etc/tv-formic, the user Firefox profile and local Magenta credential file are preserved.'
    run systemctl disable --now tv-formic.service 2>/dev/null || true
    if [ -L "$CLI_LINK" ] && [ "$(readlink "$CLI_LINK")" = "$APP_ROOT/venv/bin/tvf" ]; then
        run rm -f "$CLI_LINK"
    fi
    run rm -f "$UNIT"
    run systemctl daemon-reload
    run rm -rf "$APP_ROOT"
    exit 0
fi

if [ -z "$USER_NAME" ] || ! id "$USER_NAME" >/dev/null 2>&1; then
    echo 'Pass --user with the name of an existing local user.' >&2
    exit 2
fi
USER_ID=$(id -u "$USER_NAME")
[ "$USER_ID" -ne 0 ] || { echo 'The TV session user must not be root.' >&2; exit 2; }
check_cli_link
if [ "$ACTION" != install ]; then echo "Unknown action: $ACTION" >&2; exit 2; fi

echo "Ubuntu installer plan: $USER_NAME, tty$TTY_NUMBER, app at $APP_ROOT."
echo 'Packages: python3, python3-venv, python3-pip, xorg, xinit, openbox, firefox, mpv, x11-xserver-utils, curl.'
if [ "$DRY_RUN" -eq 1 ]; then
    printf '+ apt-get install -y python3 python3-venv python3-pip xorg xinit openbox firefox mpv x11-xserver-utils curl\n'
    printf '+ create %s and a Python virtual environment\n' "$APP_ROOT"
    printf '+ link %s to %s/venv/bin/tvf\n' "$CLI_LINK" "$APP_ROOT"
    printf '+ install tv-formic from %s\n' "$ROOT"
    printf '+ render and install %s\n' "$UNIT"
    [ "$ENABLE_SERVICE" -eq 0 ] || printf '+ systemctl enable --now tv-formic.service\n'
    exit 0
fi

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
    python3 python3-venv python3-pip xorg xinit openbox firefox mpv \
    x11-xserver-utils curl
install -d -o root -g root -m 0755 "$APP_ROOT" /etc/tv-formic
python3 -m venv "$APP_ROOT/venv"
install_from_checkout "$APP_ROOT/venv/bin/pip"
install_cli_link
install -d -o root -g root -m 0755 "$APP_ROOT/tools/futro-test-lab"
install -o root -g root -m 0755 "$ROOT/tools/futro-test-lab/session.sh" "$APP_ROOT/tools/futro-test-lab/session.sh"
install -o root -g root -m 0644 "$ROOT/tools/futro-test-lab/display.py" "$APP_ROOT/tools/futro-test-lab/display.py"
if [ ! -e /etc/tv-formic/channels.json ]; then
    install -o root -g "$USER_NAME" -m 0640 "$ROOT/config/channels.json" /etc/tv-formic/channels.json
    install -d -o root -g "$USER_NAME" -m 0750 /etc/tv-formic/icons
    if [ -d "$ROOT/config/icons" ]; then
        cp -n "$ROOT"/config/icons/* /etc/tv-formic/icons/ 2>/dev/null || true
        chown "$USER_NAME" /etc/tv-formic/icons/* 2>/dev/null || true
        chmod 0640 /etc/tv-formic/icons/* 2>/dev/null || true
    fi
fi
if [ ! -e /etc/tv-formic/magenta-channels.json ] && [ -f "$ROOT/config/magenta-channels.experimental.json" ]; then
    install -o root -g "$USER_NAME" -m 0640 "$ROOT/config/magenta-channels.experimental.json" /etc/tv-formic/magenta-channels.json
fi
sed -e "s|@TVFORMIC_USER@|$USER_NAME|g" \
    -e "s|@TVFORMIC_APP_ROOT@|$APP_ROOT|g" \
    -e "s|@TVFORMIC_TTY@|tty$TTY_NUMBER|g" \
    -e "s|@TVFORMIC_VT@|$TTY_NUMBER|g" \
    "$ROOT/tools/futro-test-lab/futro-test-lab.service.in" > "$UNIT"
chmod 0644 "$UNIT"
systemctl daemon-reload
if [ "$ENABLE_SERVICE" -eq 1 ]; then
    systemctl enable --now tv-formic.service
else
    echo 'Service installed but left disabled. Review the local display and service configuration before enabling it.'
fi
echo 'Installation complete. Run `tvf doctor` as the session user; use `tvf service start` after reviewing the TV session.'
if ! command -v geckodriver >/dev/null 2>&1; then
    echo 'geckodriver is not installed. Install a trusted compatible release and put it on PATH before using Firefox provider playback.'
fi
