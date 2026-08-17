@echo off
setlocal
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
"%ROOT%\ModOpsSupervisor.exe" package-verify --root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
