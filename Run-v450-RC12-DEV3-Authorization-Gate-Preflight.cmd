@echo off
setlocal
rem Expected success marker: MODOPS_V450_RC12_DEV3_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_BLOCKED_PENDING_EVENT62
set "ROOT=%~dp0."
if "%~1"=="" (
  "%ROOT%\ModOpsSupervisor.exe" v450-production-formal-profile-write-authorization-gate-preflight --package-root "%ROOT%"
) else (
  "%ROOT%\ModOpsSupervisor.exe" v450-production-formal-profile-write-authorization-gate-preflight --package-root "%ROOT%" --event62-evidence "%~f1"
)
set "RC=%ERRORLEVEL%"
exit /b %RC%
