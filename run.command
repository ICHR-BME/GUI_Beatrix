#!/usr/bin/env bash
# macOS: doble clic en el Finder para abrir Beatrix (abre una ventana de Terminal).
cd "$(dirname "$0")"
exec ./run.sh "$@"
