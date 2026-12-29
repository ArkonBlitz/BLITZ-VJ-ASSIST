@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
echo Local VJ console: http://127.0.0.1:8770/
echo Move both channel faders once after startup. Keep this window open.
if exist "BLITZ-VJ-ASSIST.exe" (
    ".\BLITZ-VJ-ASSIST.exe" --auto-decks
) else if exist ".venv\Scripts\python.exe" (
    ".\.venv\Scripts\python.exe" vj_main.py --auto-decks
) else (
    echo Extract the entire VJ ZIP, or run setup.bat in the source folder first.
    pause
    exit /b 1
)
if errorlevel 1 (
    pause
    exit /b 1
)
