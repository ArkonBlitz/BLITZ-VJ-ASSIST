@echo off
setlocal
cd /d "%~dp0"
"%~dp0BLITZ-VJ-ASSIST.exe" --midi
if errorlevel 1 pause
