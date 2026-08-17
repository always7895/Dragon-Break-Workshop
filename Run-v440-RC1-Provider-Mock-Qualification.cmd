@echo off
setlocal
rem MODOPS_V440_RC1_PROVIDER_MOCK_QUALIFICATION
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\Run-Provider-Mock-Qualification.ps1"
set "RC=%ERRORLEVEL%"
exit /b %RC%
