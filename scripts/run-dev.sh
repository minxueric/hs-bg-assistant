#!/usr/bin/env bash
# Launch the hs-bg-assistant in a single command for end-to-end testing.
#
# 1. clean stale procs that own our ports
# 2. start a static HTTP server that serves the content repo
# 3. start the Python backend (FastAPI / WebSocket on :8765)
# 4. (optional) start the Electron overlay on top
#
# Logs are tail-ed to the console so the user can see boot output in real time.
# Press Ctrl+C to tear everything down.
set -euo pipefail

ROOT="/Users/xumin/Code/temp/hs-bg-assistant"
CONTENT_REPO="$ROOT/content-repo"
BACKEND_DIR="$ROOT/backend"
FRONTEND_DIR="$ROOT/frontend"
CACHE_DIR="/tmp/hsbg-cache"
LOG_DIR="/tmp/hsbg-logs"
# 8765 was already taken on this machine by an unrelated process, so we move
# off the default. Update the overlay URL too if you change this.
BACKEND_PORT="${HSBG_BACKEND_PORT:-8766}"
STATIC_PORT="${HSBG_STATIC_PORT:-8089}"
mkdir -p "$LOG_DIR" "$CACHE_DIR"

cleanup() {
    echo
    echo "[stop] tearing down …"
    [[ -n "${STATIC_PID:-}" ]] && kill -9 "$STATIC_PID"  2>/dev/null || true
    [[ -n "${BACKEND_PID:-}" ]] && kill -9 "$BACKEND_PID" 2>/dev/null || true
    [[ -n "${ELECTRON_PID:-}" ]] && kill -9 "$ELECTRON_PID" 2>/dev/null || true
    exit 0
}
trap cleanup INT TERM

# (1) make sure nothing lingers on our ports
echo "[clean] killing previous instances on $STATIC_PORT / $BACKEND_PORT …"
pkill -9 -f "http.server $STATIC_PORT"  2>/dev/null || true
pkill -9 -f "python3 -m hsbg.main"      2>/dev/null || true
sleep 1

# (2) content static server – this is what backend's content_sync downloads from
echo "[static] serving $CONTENT_REPO at http://127.0.0.1:$STATIC_PORT"
( cd "$CONTENT_REPO" && python3 -m http.server "$STATIC_PORT" --bind 127.0.0.1 \
    > "$LOG_DIR/static.log" 2>&1 ) &
STATIC_PID=$!
sleep 2

if ! curl -fs -o /dev/null "http://127.0.0.1:$STATIC_PORT/manifest.json"; then
    echo "[static] FAILED — see $LOG_DIR/static.log"
    cleanup
fi
echo "[static] OK  pid=$STATIC_PID"

# (3) backend – forces build 999999 so it matches the example content pack
echo "[backend] starting hsbg.main on http://127.0.0.1:$BACKEND_PORT"
(
    cd "$BACKEND_DIR"
    HSBG_FORCE_BUILD=999999 \
    PYTHONPATH=src \
    python3 -m hsbg.main \
        --port "$BACKEND_PORT" \
        --manifest-url "http://127.0.0.1:$STATIC_PORT/manifest.json" \
        --cache-dir "$CACHE_DIR" \
        --log-level INFO \
        > "$LOG_DIR/backend.log" 2>&1
) &
BACKEND_PID=$!

# wait for the backend to be responsive
for i in {1..30}; do
    if curl -fs "http://127.0.0.1:$BACKEND_PORT/healthz" >/dev/null 2>&1; then
        echo "[backend] OK   pid=$BACKEND_PID"
        break
    fi
    sleep 0.5
done
if ! curl -fs "http://127.0.0.1:$BACKEND_PORT/healthz" >/dev/null 2>&1; then
    echo "[backend] FAILED — last 30 log lines:"
    tail -30 "$LOG_DIR/backend.log"
    cleanup
fi

# (4) Electron overlay (optional — passing --no-overlay skips it for headless QA)
START_OVERLAY=1
for arg in "$@"; do
    [[ "$arg" == "--no-overlay" ]] && START_OVERLAY=0
done

if [[ "$START_OVERLAY" == "1" ]]; then
    if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
        echo "[overlay] installing npm deps (one-time, ~1 min) …"
        ( cd "$FRONTEND_DIR" && npm install --no-fund --no-audit ) \
            > "$LOG_DIR/npm-install.log" 2>&1 || {
            echo "[overlay] npm install failed — see $LOG_DIR/npm-install.log"
            cleanup
        }
    fi
    echo "[overlay] building UI bundle …"
    ( cd "$FRONTEND_DIR" && npx vite build ) > "$LOG_DIR/vite-build.log" 2>&1
    echo "[overlay] launching Electron"
    ( cd "$FRONTEND_DIR" && npx electron . ) > "$LOG_DIR/electron.log" 2>&1 &
    ELECTRON_PID=$!
fi

echo
echo "════════════════════════════════════════════════════"
echo "  hs-bg-assistant is up. Press Ctrl+C to stop."
echo "  - backend  http://127.0.0.1:$BACKEND_PORT  (healthz, status, ws)"
echo "  - content  http://127.0.0.1:$STATIC_PORT"
echo "  - logs     $LOG_DIR/"
echo "════════════════════════════════════════════════════"

# stream backend logs so the user can watch in real time
tail -f "$LOG_DIR/backend.log"
