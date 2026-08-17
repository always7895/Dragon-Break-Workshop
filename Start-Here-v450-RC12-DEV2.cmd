@echo off
setlocal
set "ROOT=%~dp0."
call "%ROOT%\Verify-Package.cmd" || goto :fail
call "%ROOT%\Run-PowerShell-Compatibility-SelfTest.cmd" || goto :fail
call "%ROOT%\Run-v450-RC11.1-RC11-Static-Failure-Regression-Verify.cmd" || goto :fail
call "%ROOT%\Run-v450-RC11.1-RC10-Windows-Parent-Verify.cmd" || goto :fail
call "%ROOT%\Run-v450-RC12-DEV2-Authorization-Gate-Preflight.cmd" || goto :fail
echo V450_RC12_DEV2_GATE_STATUS=BLOCKED_PENDING_EVENT62
echo EVENT62_EVIDENCE_VERIFICATION_NOT_AUTORUN=true
echo RC11_1_QUALIFICATION_RERUN_FROM_RC12=PROHIBITED
echo V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false
echo HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false
echo PRODUCTION_COMMIT_COMMAND_AVAILABLE=false
echo PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false
echo MOD_ACTIVATION=false
echo PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false
echo LOOT_CANDIDATE_SORT_AUTHORIZED=false
echo LOAD_ORDER_APPLY_AUTHORIZED=false
echo CLOUD_AUTOMATIC_INVOCATION=false
exit /b 0
:fail
set "RC=%ERRORLEVEL%"
exit /b %RC%
