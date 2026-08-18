@echo off
setlocal
rem Expected success marker: MODOPS_V450_RC12_DEV4_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_READY_FOR_HUMAN_AUTHORIZATION_ARTIFACT
set "ROOT=%~dp0."
"%ROOT%\ModOpsSupervisor.exe" v450-production-formal-profile-write-authorization-gate-preflight --package-root "%ROOT%" --recognize-source-seal
set "RC=%ERRORLEVEL%"
exit /b %RC%
