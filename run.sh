#!/usr/bin/env bash
# One-command start on macOS / Linux: creates .venv, installs everything, starts Hunt at http://127.0.0.1:8000
set -euo pipefail
cd "$(dirname "$0")"

PYTHON=${PYTHON:-python3}
command -v "$PYTHON" >/dev/null || { echo "Python 3.11+ is required: https://www.python.org/downloads/"; exit 1; }

if [ ! -x .venv/bin/python ]; then
  echo "Creating virtual environment..."
  "$PYTHON" -m venv .venv
fi
PY=.venv/bin/python

echo "Installing Python packages..."
"$PY" -m pip install --quiet --disable-pip-version-check -r requirements.txt

echo "Installing the Playwright browser for Auto-fill apply..."
if ! "$PY" -m playwright install chromium; then
  echo "WARNING: Playwright browser install failed. Everything works except Auto-fill apply."
  echo "On Linux you may also need: $PY -m playwright install-deps chromium"
fi

"$PY" scripts/ensure_env.py

if [ ! -f frontend/dist/index.html ]; then
  command -v npm >/dev/null || { echo "The UI is not built and Node.js is missing. Install Node 20+ from https://nodejs.org"; exit 1; }
  echo "Building the UI..."
  (cd frontend && npm install --no-audit --no-fund && npm run build)
fi

echo
echo "Starting Hunt. Press Ctrl+C to stop."
exec "$PY" server.py
