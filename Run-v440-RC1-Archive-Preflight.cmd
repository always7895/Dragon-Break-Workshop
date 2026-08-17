@echo off
setlocal
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
if "%~1"=="" (
  "%ROOT%\ModOpsSupervisor.exe" v440-archive-preflight --package-root "%ROOT%"
) else (
  "%ROOT%\ModOpsSupervisor.exe" v440-archive-preflight --package-root "%ROOT%" --archive "%~1"
)
set "RC=%ERRORLEVEL%"
exit /b %RC%
