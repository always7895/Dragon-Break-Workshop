@echo off
setlocal
set "ROOT=%~dp0."
call "%~dp0Verify-Package.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%
call "%~dp0Run-PowerShell-Compatibility-SelfTest.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%
call "%~dp0Run-v440-RC6-RC5-Windows-Parent-Verify.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%
echo PERMANENT_INSTALL_PREFLIGHT_NOT_AUTORUN=true
echo PERMANENT_INSTALL_AUTHORIZED=false
echo FORMAL_PROFILE_WRITE_AUTHORIZED=false
echo WRITE_TRANSACTION_AVAILABLE=false
echo REAL_MO2_WRITE_ATTEMPTED=false
echo PERMANENT_MOD_INSTALL_ATTEMPTED=false
echo FORMAL_PROFILE_WRITE_ATTEMPTED=false
echo CLOUD_AUTOMATIC_INVOCATION=false
set "RC=%ERRORLEVEL%"
exit /b %RC%
