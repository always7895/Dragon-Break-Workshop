@echo off
setlocal
rem Expected supervisor success marker: V450_RC1_INSTALLER_FAILURE_REGRESSION=PASS
pushd "%~dp0."
"%~dp0ModOpsSupervisor.exe" v450-rc1-installer-failure-regression-verify --root "%~dp0."
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
