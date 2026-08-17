@echo off
setlocal
rem RC9 official Windows target gate. Uses only the accepted harmless formal canary candidate and mandatory rollback/recovery.
rem Expected success marker: MODOPS_V450_RC10_FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION=PASS
"%~dp0ModOpsSupervisor.exe" v450-formal-profile-activation-failure-injection --package-root "%~dp0."
set "RC=%ERRORLEVEL%"
exit /b %RC%
