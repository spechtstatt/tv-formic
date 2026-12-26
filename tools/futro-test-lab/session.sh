#!/bin/sh
set -eu
umask 077

APP_ROOT=${TVFORMIC_APP_ROOT:-"$HOME/src/tv-formic"}
PROFILE=${TVFORMIC_FIREFOX_PROFILE:-"$HOME/snap/firefox/common/tv-formic-test"}
PORT=${TVFORMIC_PORT:-8765}
PYTHON=${TVFORMIC_PYTHON:-python3}
FIREFOX=${TVFORMIC_FIREFOX:-firefox}
BASE_URL="http://127.0.0.1:$PORT/"

if [ ! -f "$APP_ROOT/config/channels.json" ] ||
   [ ! -f "$APP_ROOT/config/magenta-channels.experimental.json" ]; then
    echo "tv-formic config is missing under $APP_ROOT" >&2
    exit 1
fi
if [ -d "$PROFILE" ]; then
    chmod 700 "$PROFILE"
fi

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

cd "$APP_ROOT"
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
set +e
wait "$FIREFOX_PID"
set -e
echo 'Firefox exited; restarting the Futro test session' >&2
exit 1
