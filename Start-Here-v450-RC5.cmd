@echo off
setlocal
pushd "%~dp0."
call "%~dp0Verify-Package.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-PowerShell-Compatibility-SelfTest.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC5-RC1-Installer-Failure-Regression-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC5-RC2-Target-Preflight-Failure-Regression-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC5-V440-Final-Parent-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC5-RC3-Windows-Parent-Verify.cmd"
if errorlevel 1 goto :fail
call "%~dp0Run-v450-RC5-RC4-Windows-Parent-Verify.cmd"
if errorlevel 1 goto :fail
echo ACTIVATION_FAILURE_INJECTION_NOT_AUTORUN=true
echo ACTIVATION_FAILURE_INJECTION_SCENARIOS=8
echo ACTIVATION_RECOVERY_REQUIRED_SCENARIOS=2
echo FORMAL_PROFILE_WRITE_AUTHORIZED=false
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
