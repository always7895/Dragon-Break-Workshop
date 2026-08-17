@echo off
setlocal
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
"%~dp0ModOpsSupervisor.exe" v440-permanent-install-qualification --package-root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
