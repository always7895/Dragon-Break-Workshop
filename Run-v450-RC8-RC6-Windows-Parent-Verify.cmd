@echo off
setlocal
"%~dp0ModOpsSupervisor.exe" v450-rc6-windows-parent-verify --root "%~dp0."
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" echo V450_RC6_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS
exit /b %RC%
