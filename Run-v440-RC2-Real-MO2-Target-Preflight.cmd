@echo off
setlocal
set "ROOT=%~dp0"
"%ROOT%ModOpsSupervisor.exe" v440-real-mo2-preflight --package-root "%ROOT%."
set "RC=%ERRORLEVEL%"
exit /b %RC%
