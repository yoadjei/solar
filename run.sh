#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
if [ -d wheels ]; then
  python -m pip install --no-index --find-links wheels -r requirements.txt
else
  python -m pip install -r requirements.txt
fi
exec python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
