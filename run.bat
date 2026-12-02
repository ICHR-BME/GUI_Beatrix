@echo off
REM Doble clic para abrir Beatrix Control Link. La primera vez instala dependencias.
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist .venv\Scripts\python.exe (
  echo Creando entorno virtual...
  %PY% -m venv .venv || (echo No se encontro Python 3. Instala desde python.org marcando "Add to PATH". & pause & exit /b 1)
  .venv\Scripts\python.exe -m pip install --upgrade pip
  .venv\Scripts\python.exe -m pip install -r requirements.txt || (echo Fallo la instalacion. & pause & exit /b 1)
)
start "" .venv\Scripts\pythonw.exe main.py %*
