#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then python3.12 -m venv .venv; fi
if [ ! -f .venv/installed ]; then
 .venv/bin/python -m pip install -r requirements.txt
 touch .venv/installed
fi
exec .venv/bin/python app.py "$@"
