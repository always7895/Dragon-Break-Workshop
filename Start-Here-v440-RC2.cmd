@echo off
setlocal
set "ROOT=%~dp0"
call "%ROOT%Verify-Package.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%
call "%ROOT%Run-PowerShell-Compatibility-SelfTest.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%
call "%ROOT%Run-v440-RC2-RC1-Windows-Parent-Verify.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%
echo V440_RC2_OFFICIAL_ENTRY_PREFLIGHT_NOT_AUTORUN=true
echo REAL_MO2_WRITE_ATTEMPTED=false
exit /b 0
