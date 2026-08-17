@echo off
setlocal
rem Expected success marker: V450_RC11_STATIC_FAILURE_REGRESSION=PASS
set "ROOT=%~dp0."
"%ROOT%\ModOpsSupervisor.exe" v450-rc11-static-failure-regression-verify --root "%ROOT%"
set "RC=%ERRORLEVEL%"
exit /b %RC%
