@echo off
setlocal
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
"%ROOT%\ModOpsSupervisor.exe" v440-synthetic-canary --package-root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
