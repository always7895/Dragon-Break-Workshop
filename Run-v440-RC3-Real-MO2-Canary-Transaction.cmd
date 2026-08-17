@echo off
setlocal
set "ROOT=%~dp0."
"%~dp0ModOpsSupervisor.exe" v440-real-mo2-canary --package-root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
