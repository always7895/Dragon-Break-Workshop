@echo off
setlocal
rem Expected supervisor success marker: MODOPS_V450_RC6_FORMAL_PROFILE_ACTIVATION_PREFLIGHT=PASS
pushd "%~dp0."
"%~dp0ModOpsSupervisor.exe" v450-formal-profile-activation-preflight --package-root "%~dp0."
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
