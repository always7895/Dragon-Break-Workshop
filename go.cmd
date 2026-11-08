@echo off
rem Run from Explorer or a normal terminal: MO2 cannot launch tools from agent shells.
cd /d "%~dp0"
if "%~1"=="" (python -B -u tools\modops.py go --profile ModOps-Main) else (python -B -u tools\modops.py go %*)
pause
