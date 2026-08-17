@echo off
setlocal
rem Emergency recovery only after an interrupted RC7 formal activation canary. Do not run after a normal PASS.
"%~dp0ModOpsSupervisor.exe" v450-formal-profile-activation-recover --package-root "%~dp0."
set "RC=%ERRORLEVEL%"
exit /b %RC%
