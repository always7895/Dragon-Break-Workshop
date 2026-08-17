@echo off
setlocal
set "ROOT=%~dp0."
"%~dp0ModOpsSupervisor.exe" v440-real-mo2-failure-injection --package-root "%ROOT%" --confirm RUN-V440-RC5-REAL-MO2-FAILURE-INJECTION
set "RC=%ERRORLEVEL%"
exit /b %RC%
