@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if /I "%~1"=="--console" goto console
rem Build only when absent or older than the local launcher sources.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\launcher\build.ps1" -IfStale
if errorlevel 1 (
  echo [launcher] Build failed; the game has not been started.
  pause
  exit /b 1
)
start "" "%~dp0DragonBreak.exe"
exit /b %errorlevel%

:console
rem Legacy direct CLI path: elevate to avoid MO2 file ownership issues.
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '--console' -Verb RunAs"
  exit /b
)
python -B -u tools\modops.py go --profile ModOps-Main
if errorlevel 1 pause
