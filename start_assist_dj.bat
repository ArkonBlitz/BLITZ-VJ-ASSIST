@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -c "import cryptography" 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --only-binary=:all: cryptography==51.0.1
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" -m server.assist.dj
if errorlevel 1 pause
