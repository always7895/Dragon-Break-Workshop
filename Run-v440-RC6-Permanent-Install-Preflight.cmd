@echo off
setlocal
set "ROOT=%~dp0."
"%~dp0ModOpsSupervisor.exe" v440-permanent-install-preflight --package-root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
