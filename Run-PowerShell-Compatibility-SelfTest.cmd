@echo off
setlocal
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\Test-PowerShell-Compatibility-DEV5.ps1"
set "RC=%ERRORLEVEL%"
exit /b %RC%
