#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
PYTHON="$ROOT_DIR/.venv/bin/python"
VITE="$ROOT_DIR/frontend/node_modules/.bin/vite"
API_PORT=8000   # also the /api proxy target in frontend/vite.config.ts
UI_PORT=5174
cd "$ROOT_DIR"

fail() { echo "✖ $*" >&2; exit 1; }

[[ -x "$PYTHON" ]] || fail "No .venv found. Run: python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt"
[[ -x "$VITE" ]] || fail "Frontend packages are missing. Run: (cd frontend && npm install)"

port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# Only servers started from this folder, so another project's "uvicorn main:app" is left alone.
# "multiprocessing.spawn" is uvicorn's reload worker, which outlives a force-killed parent and keeps the port.
stale_servers() {
  local pid cwd
  for pid in $(pgrep -f 'uvicorn [a-z_.]*main:app|/vite( |$)|multiprocessing[.]spawn' || true); do
    cwd="$(readlink "/proc/$pid/cwd" 2>/dev/null || true)"
    case "$cwd" in "$ROOT_DIR"|"$ROOT_DIR/backend"|"$ROOT_DIR/frontend") echo "$pid" ;; esac
  done
}

echo "▶ Starting PostgreSQL and waiting until it is ready..."
docker compose up -d --wait || fail "PostgreSQL did not start. Is Docker running?"

echo "▶ Applying database migrations..."
"$PYTHON" "$ROOT_DIR/backend/migrate.py" || fail "Migrations failed; the servers were not started."

STALE="$(stale_servers)"
if [[ -n "$STALE" ]]; then
  echo "▶ Stopping servers left over from an earlier run..."
  # shellcheck disable=SC2086
  kill $STALE 2>/dev/null || true
fi
for port in "$API_PORT" "$UI_PORT"; do
  for _ in {1..20}; do port_busy "$port" || break; sleep 0.5; done
  if port_busy "$port"; then fail "Port $port is in use by another program. Stop it, then run this again."; fi
done

BACKEND_PID=""
FRONTEND_PID=""
cleanup() {
  trap - EXIT INT TERM HUP
  echo ""
  echo "▶ Shutting down FastAPI and Vite (PostgreSQL keeps running)..."
  # shellcheck disable=SC2086
  kill $BACKEND_PID $FRONTEND_PID 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT
trap 'cleanup; exit 0' INT TERM HUP

# exec makes each PID the server itself, so stopping it cannot leave an orphan behind.
echo "▶ Starting FastAPI backend on http://127.0.0.1:$API_PORT ..."
(cd "$ROOT_DIR/backend" && exec "$PYTHON" -m uvicorn main:app --host 127.0.0.1 --port "$API_PORT" --reload) &
BACKEND_PID=$!

echo "▶ Starting Vite frontend on http://127.0.0.1:$UI_PORT ..."
(cd "$ROOT_DIR/frontend" && exec "$VITE" --host 127.0.0.1 --port "$UI_PORT" --strictPort) &
FRONTEND_PID=$!

for _ in {1..60}; do
  if port_busy "$API_PORT" && port_busy "$UI_PORT"; then
    echo ""
    echo "✅ Enterprise TPRM Workbench is running:"
    echo "   UI:      http://127.0.0.1:$UI_PORT"
    echo "   API:     http://127.0.0.1:$API_PORT/docs"
    echo "   Press Ctrl+C to stop both servers."
    echo ""
    break
  fi
  kill -0 "$BACKEND_PID" 2>/dev/null && kill -0 "$FRONTEND_PID" 2>/dev/null || break
  sleep 0.5
done

# If either server exits by itself, stop the other instead of running half the app.
wait -n "$BACKEND_PID" "$FRONTEND_PID" || true
fail "A server stopped unexpectedly. See the messages above."
