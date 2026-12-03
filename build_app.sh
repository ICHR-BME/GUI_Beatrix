#!/usr/bin/env bash
# macOS: genera dist/Beatrix.app y dist/Beatrix-macOS.zip (no requiere Python para usarla).
set -e
cd "$(dirname "$0")"
./run.sh --setup                                     # crea .venv si no existe
.venv/bin/python -m pip install pyinstaller pillow
.venv/bin/python -m PyInstaller --noconfirm --windowed --name Beatrix \
  --icon assets/icon.png \
  --osx-bundle-identifier mx.tec.beatrix.controllink \
  --add-data "control_gui/check.svg:control_gui" \
  --add-data "control_gui/icon.png:control_gui" \
  --add-data "control_gui/manual:control_gui/manual" \
  --add-data "control_gui/fonts:control_gui/fonts" \
  --add-data "control_gui/chevron.svg:control_gui" \
  main.py
rm -f dist/Beatrix-macOS.zip
ditto -c -k --keepParent dist/Beatrix.app dist/Beatrix-macOS.zip
echo
echo "Listo: dist/Beatrix.app  (y dist/Beatrix-macOS.zip para compartir)"
