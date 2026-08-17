@echo off
setlocal
rem Expected supervisor success marker: MODOPS_V450_RC5_ACTIVATION_FAILURE_INJECTION=PASS
pushd "%~dp0."
"%~dp0ModOpsSupervisor.exe" v450-activation-failure-injection --package-root "%~dp0."
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
