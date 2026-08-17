@echo off
setlocal
set "ROOT=%~dp0"
"%ROOT%ModOpsSupervisor.exe" v440-rc1-windows-parent-verify --root "%ROOT%."
set "RC=%ERRORLEVEL%"
exit /b %RC%
