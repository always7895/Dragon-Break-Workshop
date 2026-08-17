@echo off
setlocal
pushd "%~dp0."
call "%~dp0Verify-Package.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-PowerShell-Compatibility-SelfTest.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC6-RC1-Installer-Failure-Regression-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC6-RC2-Target-Preflight-Failure-Regression-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC6-V440-Final-Parent-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC6-RC3-Windows-Parent-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC6-RC4-Windows-Parent-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC6-RC5-Windows-Parent-Verify.cmd"
if errorlevel 1 goto :fail
echo FORMAL_PROFILE_ACTIVATION_PREFLIGHT_NOT_AUTORUN=true
echo FORMAL_ACTIVATION_TRANSACTION_CANDIDATE=READ_ONLY
echo CANDIDATE_REPOSITORY_INSTALL_AUTHORIZED=false
echo FORMAL_PROFILE_WRITE_AUTHORIZED=false
echo PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false
echo FORMAL_WRITE_TRANSACTION_AVAILABLE=false
echo LOOT_CANDIDATE_SORT_AUTHORIZED=false
echo LOAD_ORDER_APPLY_AUTHORIZED=false
echo CLOUD_AUTOMATIC_INVOCATION=false
set "RC=0"
goto :done
:fail
set "RC=%ERRORLEVEL%"
:done
popd
exit /b %RC%
