#!/usr/bin/env bash
# macOS / Linux:  ./run.sh          (./run.sh --demo para probar sin hardware)
# En Mac también puedes hacer doble clic en run.command desde el Finder.
set -e
cd "$(dirname "$0")"

# Busca un Python 3.10+ (en Mac el de python.org o Homebrew; el de Xcode suele ser 3.9)
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "No encontré Python 3.10 o más nuevo."
  if [ "$(uname)" = "Darwin" ]; then
    echo "Instálalo desde https://www.python.org/downloads/macos/  (o: brew install python@3.12)"
  else
    echo "Instálalo con tu gestor de paquetes, p. ej.: sudo apt install python3 python3-venv"
  fi
  exit 1
fi

# Crea el entorno la primera vez (o si se rompió porque cambió el Python)
if [ ! -x .venv/bin/python ] || ! .venv/bin/python -c 'import PySide6, pyqtgraph, serial' >/dev/null 2>&1; then
  echo "Preparando el entorno (solo la primera vez, tarda un par de minutos)…"
  rm -rf .venv
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi
[ "$1" = "--setup" ] && exit 0      # build_app.sh solo quiere el entorno
exec .venv/bin/python main.py "$@"
