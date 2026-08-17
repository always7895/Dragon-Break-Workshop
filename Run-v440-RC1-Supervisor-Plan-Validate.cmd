@echo off
setlocal
if "%~1"=="" (
  echo Usage: %~nx0 ^<plan.json^>
  exit /b 2
)
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\Validate-Supervisor-Plan.ps1" -Plan "%~f1"
set "RC=%ERRORLEVEL%"
exit /b %RC%
