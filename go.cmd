@echo off
cd /d "%~dp0"
if not exist "%~dp0.git" if exist "%~dp0DragonBreak.exe" goto run
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\launcher\build.ps1" -IfStale || (echo Build failed; the game has not been started.& pause & exit /b 1)
:run
start "" "%~dp0DragonBreak.exe"
