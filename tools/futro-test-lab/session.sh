#!/bin/sh
set -eu
umask 077

APP_ROOT=${TVFORMIC_APP_ROOT:-"$HOME/src/tv-formic"}
PROFILE=${TVFORMIC_FIREFOX_PROFILE:-"$HOME/snap/firefox/common/tv-formic-test"}
PORT=${TVFORMIC_PORT:-8765}
PYTHON=${TVFORMIC_PYTHON:-python3}
FIREFOX=${TVFORMIC_FIREFOX:-firefox}
BASE_URL="http://127.0.0.1:$PORT/"
XRANDR=${TVFORMIC_XRANDR:-$(command -v xrandr || true)}
if [ -z "$XRANDR" ] && [ -x "$HOME/.local/bin/xrandr" ]; then
    XRANDR="$HOME/.local/bin/xrandr"
fi

if [ ! -f "$APP_ROOT/config/channels.json" ] ||
   [ ! -f "$APP_ROOT/config/magenta-channels.experimental.json" ]; then
    echo "tv-formic config is missing under $APP_ROOT" >&2
    exit 1
fi
if [ -d "$PROFILE" ]; then
    chmod 700 "$PROFILE"
fi

# Xorg may start with a 1024x768 framebuffer and no active connector mode.
# `--auto` selects a preferred mode from the connected display's EDID.
if [ -n "$XRANDR" ]; then
    "$XRANDR" --auto || echo 'Could not automatically activate a connected display mode' >&2
fi
cd "$APP_ROOT"
"$PYTHON" -m tvformic.virtual_display prepare-session ||
    echo 'Could not preallocate the browser staging display; using fallback playback' >&2
"$PYTHON" "$APP_ROOT/tools/futro-test-lab/display.py" keep-awake ||
    echo 'Could not disable X11 screen blanking/DPMS for this session' >&2

openbox &
OPENBOX_PID=$!
APP_PID=
cleanup() {
    if [ -n "$APP_PID" ]; then
        kill "$APP_PID" 2>/dev/null || true
        wait "$APP_PID" 2>/dev/null || true
    fi
    kill "$OPENBOX_PID" 2>/dev/null || true
    wait "$OPENBOX_PID" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 0' HUP INT TERM

"$PYTHON" -m tvformic --mode direct \
    --config "$APP_ROOT/config/channels.json" \
    --magenta-mapping "$APP_ROOT/config/magenta-channels.experimental.json" \
    --port "$PORT" &
APP_PID=$!

ready=0
attempt=0
while [ "$attempt" -lt 50 ]; do
    if ! kill -0 "$APP_PID" 2>/dev/null; then
        wait "$APP_PID" || true
        echo 'tv-formic server exited before becoming ready' >&2
        exit 1
    fi
    if curl --silent --fail "$BASE_URL/api/state" >/dev/null; then
        ready=1
        break
    fi
    attempt=$((attempt + 1))
    sleep 0.1
done
if [ "$ready" -ne 1 ]; then
    echo 'tv-formic dashboard did not become ready in time' >&2
    exit 1
fi

"$FIREFOX" --no-remote --marionette --profile "$PROFILE" --kiosk "$BASE_URL" &
FIREFOX_PID=$!
process_state() {
    if [ ! -r "/proc/$1/stat" ]; then
        printf 'X'
    else
        sed 's/^.*) //' "/proc/$1/stat" | cut -d' ' -f1
    fi
}
while :; do
    APP_STATE=$(process_state "$APP_PID")
    FIREFOX_STATE=$(process_state "$FIREFOX_PID")
    if [ "$APP_STATE" = Z ] || [ "$APP_STATE" = X ]; then
        wait "$APP_PID" 2>/dev/null || true
        echo 'tv-formic server exited; restarting it while keeping Firefox open' >&2
        sleep 1
        "$PYTHON" -m tvformic --mode direct \
            --config "$APP_ROOT/config/channels.json" \
            --magenta-mapping "$APP_ROOT/config/magenta-channels.experimental.json" \
            --port "$PORT" &
        APP_PID=$!
        ready=0
        attempt=0
        while [ "$attempt" -lt 50 ]; do
            if ! kill -0 "$APP_PID" 2>/dev/null; then
                wait "$APP_PID" 2>/dev/null || true
                break
            fi
            if curl --silent --fail "$BASE_URL/api/state" >/dev/null; then
                ready=1
                break
            fi
            attempt=$((attempt + 1))
            sleep 0.1
        done
        if [ "$ready" -ne 1 ]; then
            echo 'tv-formic server could not recover; restarting the Futro test session' >&2
            kill "$FIREFOX_PID" 2>/dev/null || true
            wait "$FIREFOX_PID" 2>/dev/null || true
            exit 1
        fi
        continue
    fi
    if [ "$FIREFOX_STATE" = Z ] || [ "$FIREFOX_STATE" = X ]; then
        break
    fi
    sleep 0.25
done
set +e
wait "$FIREFOX_PID"
set -e
echo 'Firefox exited; restarting the Futro test session' >&2
exit 1
