#!/usr/bin/env bash
# Instant Browser Mode launcher (zero Rust/Tauri compile)
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$PROJECT_ROOT/python_backend/.venv/bin/python"
[ -x "$PY" ] || PY="$(command -v python3 || command -v python)"

BACKEND_PID=""
WEB_PID=""
cleanup() {
    [ -n "$WEB_PID" ] && kill "$WEB_PID" 2>/dev/null || true
    [ -n "$BACKEND_PID" ] && kill "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting Forge backend on http://localhost:8765 ..."
(cd "$PROJECT_ROOT/python_backend" && "$PY" app.py) &
BACKEND_PID=$!

# Wait briefly for backend health
for _ in $(seq 1 20); do
    curl -sf http://localhost:8765/health >/dev/null 2>&1 && break
    sleep 0.5
done

echo "Serving Forge UI on http://localhost:3000 (Ctrl+C to stop)..."
"$PY" -m http.server 3000 -d "$PROJECT_ROOT/src" &
WEB_PID=$!

command -v xdg-open >/dev/null 2>&1 && xdg-open http://localhost:3000 >/dev/null 2>&1 || true
wait "$WEB_PID"
