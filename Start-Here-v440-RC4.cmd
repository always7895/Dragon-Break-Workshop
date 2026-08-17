@echo off
setlocal
set "ROOT=%~dp0."
call "%~dp0Verify-Package.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%
call "%~dp0Run-PowerShell-Compatibility-SelfTest.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%
call "%~dp0Run-v440-RC4-RC2-Target-Parent-Verify.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%
call "%~dp0Run-v440-RC4-RC3-Failure-Regression-Verify.cmd"
if errorlevel 1 exit /b %ERRORLEVEL%
echo REAL_MO2_CANARY_TRANSACTION_NOT_AUTORUN=true
echo REAL_MO2_WRITE_SCOPE=DISPOSABLE_CANARY_ONLY
echo PERMANENT_MOD_INSTALL_ATTEMPTED=false
echo FORMAL_PROFILE_WRITE_ATTEMPTED=false
set "RC=%ERRORLEVEL%"
exit /b %RC%
