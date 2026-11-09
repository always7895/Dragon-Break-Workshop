@echo off
rem Run from Explorer or a normal terminal: MO2 cannot launch tools from agent shells.
rem Always elevate so files created by earlier elevated runs stay accessible.
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
cd /d "%~dp0"
python -B -u tools\modops.py go --profile ModOps-Main
if errorlevel 1 pause
