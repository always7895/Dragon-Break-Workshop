@echo off
setlocal
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
"%ROOT%\ModOpsSupervisor.exe" v431-final-parent-verify --root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
