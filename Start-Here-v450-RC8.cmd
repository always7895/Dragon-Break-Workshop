@echo off
setlocal
pushd "%~dp0."
call "%~dp0Verify-Package.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-PowerShell-Compatibility-SelfTest.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC8-RC1-Installer-Failure-Regression-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC8-RC2-Target-Preflight-Failure-Regression-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC8-V440-Final-Parent-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC8-RC3-Windows-Parent-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC8-RC4-Windows-Parent-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC8-RC5-Windows-Parent-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC8-RC6-Windows-Parent-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC8-RC7-Canary-Failure-Regression-Verify.cmd"
if errorlevel 1 goto :fail
echo FORMAL_PROFILE_ACTIVATION_CANARY_NOT_AUTORUN=true
echo FORMAL_PROFILE_ACTIVATION_CANARY_WRITE_TRANSACTION_AVAILABLE=true
echo CANDIDATE_REPOSITORY_CANARY_INSTALL_AUTHORIZED=true
echo FORMAL_CANARY_PROFILE_WRITE_AUTHORIZED=true
echo MANDATORY_ROLLBACK=true
echo PRODUCTION_CANDIDATE_REPOSITORY_INSTALL_AUTHORIZED=false
echo PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false
echo PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false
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
