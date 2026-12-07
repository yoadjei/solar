#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
python -m pip download --only-binary=:all: -r requirements.txt --dest wheels
python -m pip install --no-index --find-links wheels -r requirements.txt
