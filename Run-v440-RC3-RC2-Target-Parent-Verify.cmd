@echo off
setlocal
set "ROOT=%~dp0."
"%~dp0ModOpsSupervisor.exe" v440-rc2-target-parent-verify --root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
