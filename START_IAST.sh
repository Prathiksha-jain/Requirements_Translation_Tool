#!/usr/bin/env bash
# Start the IAST Requirements Translator on Linux.
# Double-click in the file manager ("Run as a program") or run ./START_IAST.sh
cd "$(dirname "$0")" || exit 1
PORT="${PORT:-8000}"
if [ ! -x .venv/bin/python ]; then
  echo "The Python environment (.venv) is missing. See docs/LINUX.md to set it up."
  read -r -p "Press Enter to close." _; exit 1
fi
if command -v ss >/dev/null && ss -ltn "( sport = :$PORT )" | grep -q LISTEN; then
  echo "Port $PORT is already in use. If the translator is already running, open http://127.0.0.1:$PORT"
  echo "Otherwise start it on another port, for example:  PORT=8010 ./START_IAST.sh"
  read -r -p "Press Enter to close." _; exit 1
fi
echo "Starting IAST Requirements Translator locally."
echo "Open http://127.0.0.1:$PORT in your browser."
echo "Keep this window open. Press Ctrl+C to stop the server."
export PYTHONNOUSERSITE=1
exec .venv/bin/python -s -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT"
