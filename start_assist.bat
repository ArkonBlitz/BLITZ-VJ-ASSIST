@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYEXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
  echo Run setup.bat first.
  pause
  exit /b 1
)
"%PYEXE%" -c "import av, cryptography" 2>nul
if errorlevel 1 (
  "%PYEXE%" -m pip install --only-binary=:all: av==16.0.1 cryptography==51.0.1
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
"%PYEXE%" -m server.assist.app
if errorlevel 1 pause
