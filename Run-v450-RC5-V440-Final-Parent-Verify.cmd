@echo off
setlocal
rem Expected supervisor success marker: V440_FINAL_ACCEPTANCE_PARENT_LOCK=PASS
pushd "%~dp0."
"%~dp0ModOpsSupervisor.exe" v450-v440-final-parent-verify --root "%~dp0."
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
