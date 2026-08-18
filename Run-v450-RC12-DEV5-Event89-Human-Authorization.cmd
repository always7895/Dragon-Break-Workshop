@echo off
setlocal
set "ROOT=%~dp0."
set "OUT=%ROOT%\_event89-verification"
if not exist "%OUT%" mkdir "%OUT%"
"%ROOT%\ModOpsEvent89AuthVerifier.exe" --package-root "%ROOT%" --out "%OUT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
