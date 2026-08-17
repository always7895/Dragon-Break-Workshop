@echo off
setlocal
rem Expected supervisor success marker: V450_RC2_TARGET_PREFLIGHT_FAILURE_REGRESSION=PASS
pushd "%~dp0."
"%~dp0ModOpsSupervisor.exe" v450-rc2-target-preflight-failure-regression-verify --root "%~dp0."
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
