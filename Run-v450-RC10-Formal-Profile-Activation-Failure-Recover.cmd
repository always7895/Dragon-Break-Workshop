@echo off
setlocal
rem Emergency recovery only after an interrupted RC9 formal failure-injection scenario. Do not run after a clean PASS.
"%~dp0ModOpsSupervisor.exe" v450-formal-profile-activation-failure-recover --package-root "%~dp0."
set "RC=%ERRORLEVEL%"
exit /b %RC%
