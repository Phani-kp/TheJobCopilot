#!/usr/bin/env bash
# Start JobPilot: sets up the venv + browser + dashboard build on first run, then serves
# everything on http://127.0.0.1:8000 (bound to localhost only).
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if [ ! -d .venv ]; then
  echo "==> Creating virtualenv (.venv)"
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
if [ -f .venv/bin/activate ]; then source .venv/bin/activate; else source .venv/Scripts/activate; fi

if [ ! -f .venv/.deps-installed ] || [ requirements.txt -nt .venv/.deps-installed ]; then
  echo "==> Installing Python dependencies"
  pip install -q -r requirements.txt
  echo "==> Installing Playwright Chromium"
  python -m playwright install chromium
  touch .venv/.deps-installed
fi

[ -f .env ] || cp .env.example .env

if [ ! -d frontend/dist ] || [ -n "$(find frontend/src frontend/index.html -newer frontend/dist -print -quit 2>/dev/null)" ]; then
  echo "==> Building dashboard"
  (cd frontend && { [ -d node_modules ] || npm install --no-fund --no-audit; } && npm run build)
fi

HOST=$(grep -E '^JOBPILOT_HOST=' .env | cut -d= -f2 || true); HOST=${HOST:-127.0.0.1}
PORT=$(grep -E '^JOBPILOT_PORT=' .env | cut -d= -f2 || true); PORT=${PORT:-8000}
echo "==> JobPilot running at http://$HOST:$PORT  (Ctrl+C to stop)"
cd backend
exec python -m uvicorn app.main:app --host "$HOST" --port "$PORT"
