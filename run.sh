#!/usr/bin/env bash
# Linux / macOS: ./run.sh   (./run.sh --demo para probar sin hardware)
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
fi
exec .venv/bin/python main.py "$@"
