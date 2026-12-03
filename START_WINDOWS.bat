@echo off
setlocal
cd /d "%~dp0"
set "PYTHON_CMD=py -3"
py -3 --version >nul 2>&1 || set "PYTHON_CMD=python"
%PYTHON_CMD% --version >nul 2>&1 || (echo Python 3 is required. Install from https://www.python.org/downloads/ and enable PATH. & pause & exit /b 1)
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  %PYTHON_CMD% -m venv .venv || (pause & exit /b 1)
)
".venv\Scripts\python.exe" -c "import flask, reportlab, waitress, psycopg; from vercel.blob import sync" >nul 2>&1 || (
  echo Installing dependencies - internet required on first run...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Setup failed. & pause & exit /b 1)
)
echo Open http://127.0.0.1:5000 in your browser. Press Ctrl+C to stop.
".venv\Scripts\python.exe" -m waitress --listen=127.0.0.1:5000 wsgi:app
if errorlevel 1 pause
