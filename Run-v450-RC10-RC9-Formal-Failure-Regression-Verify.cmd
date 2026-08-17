@echo off
setlocal
rem Expected success marker: V450_RC9_FORMAL_FAILURE_REGRESSION=PASS
"%~dp0ModOpsSupervisor.exe" v450-rc9-formal-failure-regression-verify --root "%~dp0."
set "RC=%ERRORLEVEL%"
exit /b %RC%
