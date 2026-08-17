@echo off
setlocal
rem MODOPS_V440_RC1_LOCAL_MODEL_ATTESTATION
for %%I in ("%~dp0.") do set "ROOT=%%~fI"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\Run-Local-Model-Attestation.ps1"
set "RC=%ERRORLEVEL%"
exit /b %RC%
