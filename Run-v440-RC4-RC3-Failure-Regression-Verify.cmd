@echo off
setlocal
set "ROOT=%~dp0."
"%~dp0ModOpsSupervisor.exe" v440-rc3-failure-regression-verify --root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
