@echo off
setlocal
set "ROOT=%~dp0."
"%~dp0ModOpsSupervisor.exe" v440-rc4-windows-parent-verify --root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
