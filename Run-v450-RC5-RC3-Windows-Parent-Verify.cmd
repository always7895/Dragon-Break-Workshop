@echo off
setlocal
rem Expected supervisor success marker: V450_RC3_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS
pushd "%~dp0."
"%~dp0ModOpsSupervisor.exe" v450-rc3-windows-parent-verify --root "%~dp0."
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
