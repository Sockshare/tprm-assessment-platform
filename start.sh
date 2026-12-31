#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

echo "▶ Starting PostgreSQL container..."
docker compose up -d

echo "▶ Stopping any stale Vite or Uvicorn processes..."
pkill -f "uvicorn main:app" 2>/dev/null || true
pkill -f "vite.*5174" 2>/dev/null || true

cleanup() {
  echo ""
  echo "▶ Shutting down FastAPI and Vite..."
  kill "${BACKEND_PID:-}" "${FRONTEND_PID:-}" 2>/dev/null || true
  exit 0
}
trap cleanup INT TERM

echo "▶ Starting FastAPI backend on http://127.0.0.1:8010 ..."
source "$ROOT_DIR/.venv/bin/activate"
uvicorn main:app --app-dir "$ROOT_DIR/backend" --host 127.0.0.1 --port 8010 --reload &
BACKEND_PID=$!

echo "▶ Starting Vite frontend on http://127.0.0.1:5174 ..."
(cd "$ROOT_DIR/frontend" && npx vite --host 127.0.0.1 --port 5174 --strictPort) &
FRONTEND_PID=$!

echo ""
echo "✅ Enterprise TPRM Workbench is running:"
echo "   UI:      http://127.0.0.1:5174"
echo "   API:     http://127.0.0.1:8010/docs"
echo "   Press Ctrl+C to stop both servers."
echo ""

wait
