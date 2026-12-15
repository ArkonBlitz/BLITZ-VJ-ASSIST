@echo off
setlocal
cd /d "%~dp0"
"%~dp0BLITZ-VJ-ASSIST.exe" --bridge
if errorlevel 1 pause
