@echo off
setlocal
rem Expected supervisor success marker: V450_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS
pushd "%~dp0."
"%~dp0ModOpsSupervisor.exe" v450-rc5-windows-parent-verify --root "%~dp0."
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
