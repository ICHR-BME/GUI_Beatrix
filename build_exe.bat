@echo off
REM Genera dist\Beatrix-Control-Link.exe (un solo archivo, no requiere Python).
cd /d "%~dp0"
where py >/dev/null 2>/dev/null && (set PY=py -3) || (set PY=python)
if not exist .venv\Scripts\python.exe (
  %PY% -m venv .venv || (echo No se encontro Python 3. & pause & exit /b 1)
  .venv\Scripts\python.exe -m pip install -r requirements.txt
)
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --name Beatrix-Control-Link --icon assets\icon.ico --add-data "control_gui\check.svg;control_gui" --add-data "control_gui\icon.png;control_gui" --add-data "control_gui\manual;control_gui\manual" --add-data "control_gui\fonts;control_gui\fonts" --add-data "control_gui\chevron.svg;control_gui" main.py
echo.
echo Listo: dist\Beatrix-Control-Link.exe
pause
