@echo off
setlocal
rem Expected success marker: V450_RC8_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS
"%~dp0ModOpsSupervisor.exe" v450-rc8-windows-parent-verify --root "%~dp0."
set "RC=%ERRORLEVEL%"
exit /b %RC%
