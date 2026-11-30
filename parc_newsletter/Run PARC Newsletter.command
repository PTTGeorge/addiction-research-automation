#!/bin/bash
# Launch the locally hosted newsletter dashboard.
cd "$(dirname "$0")" || exit 1
if [ -x "../.venv/bin/python" ]; then
  PY="../.venv/bin/python"
else
  PY="$(command -v python3)"
fi
if [ -z "$PY" ]; then
  echo "Python 3 was not found. See README.md." >&2
  exit 1
fi
exec "$PY" newsletter_app.py
