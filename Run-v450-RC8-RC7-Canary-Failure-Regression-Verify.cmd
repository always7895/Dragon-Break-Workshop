@echo off
setlocal
rem RC8 package-local regression lock for the accepted RC7 Windows canary failure.
rem Expected marker: V450_RC7_FORMAL_CANARY_FAILURE_REGRESSION=PASS
"%~dp0ModOpsSupervisor.exe" v450-rc7-canary-failure-regression-verify --root "%~dp0."
set "RC=%ERRORLEVEL%"
exit /b %RC%
