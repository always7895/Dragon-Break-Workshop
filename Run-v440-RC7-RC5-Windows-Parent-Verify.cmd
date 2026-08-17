@echo off
setlocal
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
"%~dp0ModOpsSupervisor.exe" v440-rc5-windows-parent-verify --root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
