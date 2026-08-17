@echo off
setlocal
rem Expected success marker: V450_RC10_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS
set "ROOT=%~dp0."
"%ROOT%\ModOpsSupervisor.exe" v450-rc10-windows-parent-verify --root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
