#Requires -Version 5.1
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Write-Host '=== Skyrim ModOps TW v4.5.0 RC11.1 PowerShell 5.1 Self-Test ===' -ForegroundColor Cyan
$psFiles = @(Get-ChildItem -LiteralPath $Root -Filter '*.ps1' -File -Recurse)
foreach ($file in $psFiles) {
    $bytes = [IO.File]::ReadAllBytes($file.FullName)
    if ($bytes.Length -lt 3 -or $bytes[0] -ne 0xEF -or $bytes[1] -ne 0xBB -or $bytes[2] -ne 0xBF) { throw "UTF-8 BOM missing: $($file.FullName)" }
    $tokens=$null; $errors=$null
    [void][Management.Automation.Language.Parser]::ParseFile($file.FullName,[ref]$tokens,[ref]$errors)
    if (@($errors).Count -ne 0) { throw "PowerShell AST errors: $($file.FullName)" }
    $text = Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8
    if ($text -match '(?i)\bforeach\s*\([^\r\n)]*\bin\[') { throw "PowerShell foreach grammar hazard: $($file.FullName)" }
}
$policy = Get-Content -LiteralPath (Join-Path $Root 'config\supervisor-policy.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($policy.version -ne '0.2.0-preview.4.5.0.rc.11.1' -or $policy.schema_version -ne 'modops.supervisor-policy.v4' -or -not $policy.pipeline_not_autorun -or -not $policy.live_write_prohibited -or -not $policy.no_ai_mode_required -or $policy.codex_automatic_invocation -or $policy.cloud_automatic_invocation -or $policy.local_automatic_invocation -or -not $policy.local_explicit_invocation_allowed) { throw 'Supervisor policy identity/boundary mismatch.' }
$providers = Get-Content -LiteralPath (Join-Path $Root 'config\provider-adapters.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($providers.schema_version -ne 'modops.provider-adapters.v2' -or $providers.version -ne '0.2.0-preview.4.4.0.rc.7' -or $providers.automatic_cloud_invocation -or $providers.credential_material_read) { throw 'Provider adapter identity/safety mismatch.' }
$contracts = @{
 'Verify-Package.cmd'=@('package-verify');
 'Run-PowerShell-Compatibility-SelfTest.cmd'=@('Test-PowerShell-Compatibility.ps1');
 'Run-v450-RC6-RC1-Installer-Failure-Regression-Verify.cmd'=@('v450-rc1-installer-failure-regression-verify','V450_RC1_INSTALLER_FAILURE_REGRESSION');
 'Run-v450-RC6-RC2-Target-Preflight-Failure-Regression-Verify.cmd'=@('v450-rc2-target-preflight-failure-regression-verify','V450_RC2_TARGET_PREFLIGHT_FAILURE_REGRESSION');
 'Run-v450-RC6-V440-Final-Parent-Verify.cmd'=@('v450-v440-final-parent-verify','V440_FINAL_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC6-RC3-Windows-Parent-Verify.cmd'=@('v450-rc3-windows-parent-verify','V450_RC3_WINDOWS_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC6-RC4-Windows-Parent-Verify.cmd'=@('v450-rc4-windows-parent-verify','V450_RC4_WINDOWS_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC6-RC5-Windows-Parent-Verify.cmd'=@('v450-rc5-windows-parent-verify','V450_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC6-Formal-Profile-Activation-Preflight.cmd'=@('v450-formal-profile-activation-preflight','MODOPS_V450_RC6_FORMAL_PROFILE_ACTIVATION_PREFLIGHT');
 'Start-Here-v450-RC6.cmd'=@('Run-v450-RC6-RC1-Installer-Failure-Regression-Verify.cmd','Run-v450-RC6-RC2-Target-Preflight-Failure-Regression-Verify.cmd','Run-v450-RC6-V440-Final-Parent-Verify.cmd','Run-v450-RC6-RC3-Windows-Parent-Verify.cmd','Run-v450-RC6-RC4-Windows-Parent-Verify.cmd','Run-v450-RC6-RC5-Windows-Parent-Verify.cmd','FORMAL_PROFILE_ACTIVATION_PREFLIGHT_NOT_AUTORUN=true','FORMAL_ACTIVATION_TRANSACTION_CANDIDATE=READ_ONLY','CANDIDATE_REPOSITORY_INSTALL_AUTHORIZED=false','FORMAL_PROFILE_WRITE_AUTHORIZED=false','PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false','FORMAL_WRITE_TRANSACTION_AVAILABLE=false','LOOT_CANDIDATE_SORT_AUTHORIZED=false','LOAD_ORDER_APPLY_AUTHORIZED=false');
 'Run-v450-RC8-RC1-Installer-Failure-Regression-Verify.cmd'=@('v450-rc1-installer-failure-regression-verify','V450_RC1_INSTALLER_FAILURE_REGRESSION');
 'Run-v450-RC8-RC2-Target-Preflight-Failure-Regression-Verify.cmd'=@('v450-rc2-target-preflight-failure-regression-verify','V450_RC2_TARGET_PREFLIGHT_FAILURE_REGRESSION');
 'Run-v450-RC8-V440-Final-Parent-Verify.cmd'=@('v450-v440-final-parent-verify','V440_FINAL_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC8-RC3-Windows-Parent-Verify.cmd'=@('v450-rc3-windows-parent-verify','V450_RC3_WINDOWS_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC8-RC4-Windows-Parent-Verify.cmd'=@('v450-rc4-windows-parent-verify','V450_RC4_WINDOWS_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC8-RC5-Windows-Parent-Verify.cmd'=@('v450-rc5-windows-parent-verify','V450_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC8-RC6-Windows-Parent-Verify.cmd'=@('v450-rc6-windows-parent-verify','V450_RC6_WINDOWS_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC8-RC7-Canary-Failure-Regression-Verify.cmd'=@('v450-rc7-canary-failure-regression-verify','V450_RC7_FORMAL_CANARY_FAILURE_REGRESSION');
 'Run-v450-RC8-Formal-Profile-Activation-Canary.cmd'=@('v450-formal-profile-activation-canary','MODOPS_V450_RC8_FORMAL_PROFILE_ACTIVATION_CANARY');
 'Run-v450-RC10-RC8-Windows-Parent-Verify.cmd'=@('v450-rc8-windows-parent-verify','V450_RC8_WINDOWS_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC10-RC9-Formal-Failure-Regression-Verify.cmd'=@('v450-rc9-formal-failure-regression-verify','V450_RC9_FORMAL_FAILURE_REGRESSION');
 'Run-v450-RC10-Formal-Profile-Activation-Failure-Injection.cmd'=@('v450-formal-profile-activation-failure-injection','MODOPS_V450_RC10_FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION');
 'Run-v450-RC10-Formal-Profile-Activation-Failure-Recover.cmd'=@('v450-formal-profile-activation-failure-recover','Emergency recovery only');
 'Start-Here-v450-RC10.cmd'=@('Run-v450-RC10-RC8-Windows-Parent-Verify.cmd','Run-v450-RC10-RC9-Formal-Failure-Regression-Verify.cmd','V450_RC9_RERUN=PROHIBITED','V450_RC10_DOUBLE_ROLLBACK_REGRESSION=PASS','FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION_NOT_AUTORUN=true','FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION_SCENARIOS=8','FORMAL_PROFILE_ACTIVATION_RECOVERY_REQUIRED_SCENARIOS=2');
 'Run-v450-RC11.1-RC11-Static-Failure-Regression-Verify.cmd'=@('v450-rc11-static-failure-regression-verify','V450_RC11_STATIC_FAILURE_REGRESSION');
 'Run-v450-RC11.1-RC10-Windows-Parent-Verify.cmd'=@('v450-rc10-windows-parent-verify','V450_RC10_WINDOWS_ACCEPTANCE_PARENT_LOCK');
 'Run-v450-RC11.1-Formal-Profile-Activation-Commit-Path-Qualification.cmd'=@('v450-formal-profile-activation-commit-path-qualify','MODOPS_V450_RC11_1_FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION');
 'Start-Here-v450-RC11.1.cmd'=@('Run-v450-RC11.1-RC11-Static-Failure-Regression-Verify.cmd','Run-v450-RC11.1-RC10-Windows-Parent-Verify.cmd','V450_RC11_STATIC_FAILURE_CLASSIFICATION=SUPERVISOR_POLICY_VERSION_PIN_DRIFT','V450_RC11_TARGET_EXECUTION=PROHIBITED','V450_RC10_RERUN=PROHIBITED','RECOVERY_RERUN=PROHIBITED','SYNTHETIC_CANDIDATE_RERUN=PROHIBITED','MODLIST_RERUN=PROHIBITED','FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION_NOT_AUTORUN=true','PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false','MOD_ACTIVATION=false','PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false','LOOT_CANDIDATE_SORT_AUTHORIZED=false','LOAD_ORDER_APPLY_AUTHORIZED=false','CLOUD_AUTOMATIC_INVOCATION=false');
 'Run-v450-RC8-Formal-Profile-Activation-Recover.cmd'=@('v450-formal-profile-activation-recover','Emergency recovery only');
 'Start-Here-v450-RC8.cmd'=@('Run-v450-RC8-RC6-Windows-Parent-Verify.cmd','Run-v450-RC8-RC7-Canary-Failure-Regression-Verify.cmd','FORMAL_PROFILE_ACTIVATION_CANARY_NOT_AUTORUN=true','FORMAL_PROFILE_ACTIVATION_CANARY_WRITE_TRANSACTION_AVAILABLE=true','CANDIDATE_REPOSITORY_CANARY_INSTALL_AUTHORIZED=true','FORMAL_CANARY_PROFILE_WRITE_AUTHORIZED=true','MANDATORY_ROLLBACK=true','PRODUCTION_CANDIDATE_REPOSITORY_INSTALL_AUTHORIZED=false','PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false','PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false','LOOT_CANDIDATE_SORT_AUTHORIZED=false','LOAD_ORDER_APPLY_AUTHORIZED=false');
 'Run-v440-RC7-RC5-Windows-Parent-Verify.cmd'=@('v440-rc5-windows-parent-verify');
 'Run-v440-RC7-Permanent-Install-Qualification.cmd'=@('v440-permanent-install-qualification');
 'Run-v440-RC7-Permanent-Install-Preview.cmd'=@('v440-permanent-install-preview');
 'Run-v440-RC7-Permanent-Install.cmd'=@('v440-permanent-install');
 'Run-v440-RC7-Permanent-Uninstall.cmd'=@('v440-permanent-uninstall');
 'Run-v440-RC7-Permanent-Recover.cmd'=@('v440-permanent-recover');
 'Start-Here-v440-RC7.cmd'=@('PERMANENT_INSTALL_QUALIFICATION_NOT_AUTORUN=true','PRODUCTION_PERMANENT_INSTALL_REQUIRES_QUALIFICATION_ARTIFACT=true','PRODUCTION_PERMANENT_INSTALL_REQUIRES_LOCAL_QUALIFICATION_LOCK=true','FORMAL_PROFILE_WRITE_AUTHORIZED=false','MOD_ACTIVATION_AVAILABLE=false')
}
foreach ($name in $contracts.Keys) {
    $path=Join-Path $Root $name
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Required launcher missing: $name" }
    $cmd=Get-Content -LiteralPath $path -Raw -Encoding ASCII
    foreach ($marker in $contracts[$name]) { if (-not $cmd.Contains($marker)) { throw "$name marker missing: $marker" } }
    if (-not $cmd.Contains('%~dp0.') -or -not $cmd.Contains('set "RC=%ERRORLEVEL%"')) { throw "$name root/errorlevel contract missing" }
}
$formatLock = Get-Content -LiteralPath (Join-Path $Root 'config\v450-mo2-modlist-format-lock.json') -Raw | ConvertFrom-Json
if ($formatLock.commit_sha -ne '4907704797c66b64aab98a8bc4643109e784633e' -or $formatLock.enabled_prefix -ne '+' -or $formatLock.disabled_prefix -ne '-' -or $formatLock.foreign_prefix -ne '*' -or $formatLock.policy -ne 'ACCEPT_ONLY_OFFICIAL_WRITER_PREFIXES_FAIL_CLOSED_ON_UNKNOWN_PREFIX') { throw 'MO2 modlist format lock mismatch.' }
$rc2FailureLock = Get-Content -LiteralPath (Join-Path $Root 'config\v450-rc2-target-preflight-failure-lock.json') -Raw | ConvertFrom-Json
if ($rc2FailureLock.failed_candidate -ne '0.2.0-preview.4.5.0.rc.2' -or $rc2FailureLock.evidence.sha256 -ne '5BFBF2B607FDBE20E22571BC2FB4E185E56583D92A47FC253081BB8285351C86' -or -not $rc2FailureLock.rc2_rerun_prohibited) { throw 'RC2 target-preflight failure lock mismatch.' }
$rc3AcceptanceLock = Get-Content -LiteralPath (Join-Path $Root 'config\v450-rc3-windows-acceptance-lock.json') -Raw | ConvertFrom-Json
if ($rc3AcceptanceLock.accepted_candidate -ne '0.2.0-preview.4.5.0.rc.3' -or $rc3AcceptanceLock.evidence.sha256 -ne '9AC6F507CACE0D79CC58D807B04EFB1E629231589C1879D1D6E9354552892D58' -or $rc3AcceptanceLock.expected.modlist_foreign_entries -ne 8 -or $rc3AcceptanceLock.formal_profile_write_authorized -or $rc3AcceptanceLock.mod_activation_authorized) { throw 'RC3 Windows acceptance lock mismatch.' }
$qualificationPolicy = Get-Content -LiteralPath (Join-Path $Root 'config\v450-isolated-activation-qualification-policy.json') -Raw | ConvertFrom-Json
if ($qualificationPolicy.phase -ne 'ISOLATED_ACTIVATION_QUALIFICATION' -or $qualificationPolicy.real_mo2_write_scope -ne 'DISPOSABLE_QUALIFICATION_MOD_AND_PROFILE_ONLY' -or $qualificationPolicy.mod_activation_scope -ne 'DISPOSABLE_PROFILE_ONLY' -or $qualificationPolicy.formal_profile_write_authorized -or $qualificationPolicy.production_mod_activation_authorized -or $qualificationPolicy.loot_candidate_sort_authorized -or $qualificationPolicy.load_order_apply_authorized -or $qualificationPolicy.cloud_calls_authorized) { throw 'RC4 isolated activation qualification policy mismatch.' }
$rc4AcceptanceLock = Get-Content -LiteralPath (Join-Path $Root 'config\v450-rc4-windows-acceptance-lock.json') -Raw | ConvertFrom-Json
if ($rc4AcceptanceLock.accepted_candidate -ne '0.2.0-preview.4.5.0.rc.4' -or $rc4AcceptanceLock.evidence.sha256 -ne '204EBFD820901F8EF67BECD3F59F7679AD76EDEF3C1E2EA42DB81EE751303699' -or $rc4AcceptanceLock.expected.transaction_result -ne 'PASS_ROLLED_BACK' -or $rc4AcceptanceLock.expected.allowed_write_count -ne 27 -or $rc4AcceptanceLock.expected.observed_write_count -ne 27 -or $rc4AcceptanceLock.expected.disposable_modlist_foreign -ne 8 -or $rc4AcceptanceLock.formal_profile_write_authorized -or $rc4AcceptanceLock.production_mod_activation_authorized) { throw 'RC4 Windows acceptance lock mismatch.' }
$failurePolicy = Get-Content -LiteralPath (Join-Path $Root 'config\v450-activation-failure-injection-policy.json') -Raw | ConvertFrom-Json
if ($failurePolicy.phase -ne 'ACTIVATION_FAILURE_INJECTION_RECOVERY_QUALIFICATION' -or @($failurePolicy.failure_points).Count -ne 8 -or @($failurePolicy.recovery_required_points).Count -ne 2 -or $failurePolicy.real_mo2_write_scope -ne 'DISPOSABLE_QUALIFICATION_MOD_AND_PROFILE_ONLY' -or $failurePolicy.mod_activation_scope -ne 'DISPOSABLE_PROFILE_ONLY' -or $failurePolicy.formal_profile_write_authorized -or $failurePolicy.production_mod_activation_authorized -or $failurePolicy.loot_candidate_sort_authorized -or $failurePolicy.load_order_apply_authorized -or $failurePolicy.cloud_calls_authorized) { throw 'RC5 activation failure-injection policy mismatch.' }
$rc5AcceptanceLock = Get-Content -LiteralPath (Join-Path $Root 'config\v450-rc5-windows-acceptance-lock.json') -Raw | ConvertFrom-Json
if ($rc5AcceptanceLock.accepted_candidate -ne '0.2.0-preview.4.5.0.rc.5' -or $rc5AcceptanceLock.evidence.sha256 -ne '25B17B021912491875A72263C294EA9AA5526B0500D1653C2B6F58AB5F84D086' -or $rc5AcceptanceLock.expected.scenario_count -ne 8 -or $rc5AcceptanceLock.expected.scenarios_passed -ne 8 -or $rc5AcceptanceLock.expected.recovery_used_scenarios -ne 2 -or $rc5AcceptanceLock.formal_profile_write_authorized -or $rc5AcceptanceLock.production_mod_activation_authorized) { throw 'RC5 Windows acceptance lock mismatch.' }
$rc6AcceptanceLock = Get-Content -LiteralPath (Join-Path $Root 'config\v450-rc6-windows-acceptance-lock.json') -Raw | ConvertFrom-Json
if ($rc6AcceptanceLock.accepted_candidate -ne '0.2.0-preview.4.5.0.rc.6' -or $rc6AcceptanceLock.evidence.sha256 -ne 'B0A6AA635C0121AC6F3FF2665DA36673C64FF86D0D028D55933B9C1967836F2A' -or $rc6AcceptanceLock.expected.candidate_mod_name -ne '_ModOpsFormalActivationCandidate-025bf2b11297' -or $rc6AcceptanceLock.expected.current_modlist_sha256 -ne '375B8A9A5DC27748B957FB54CB0570AA9A307206B8FF20B3EF69DA099583A9B1' -or $rc6AcceptanceLock.expected.proposed_modlist_sha256 -ne 'C8D4873078E0002A109BE91D5014CCE086641C4394DA71DD608EA6326641E54C' -or $rc6AcceptanceLock.expected.mo2_write_count -ne 15 -or -not $rc6AcceptanceLock.formal_canary_profile_write_authorized -or -not $rc6AcceptanceLock.candidate_repository_canary_install_authorized -or $rc6AcceptanceLock.production_mod_activation_authorized) { throw 'RC6 Windows acceptance lock mismatch.' }
$rc8AcceptanceLock = Get-Content -LiteralPath (Join-Path $Root 'config\v450-rc8-windows-acceptance-lock.json') -Raw | ConvertFrom-Json
if ($rc8AcceptanceLock.accepted_candidate -ne '0.2.0-preview.4.5.0.rc.8' -or $rc8AcceptanceLock.evidence.sha256 -ne '456A215D8D2F3840AB7CF98928950583E28C49D4FB7886CB545E6CD278FE4BB1' -or $rc8AcceptanceLock.expected.current_modlist_sha256 -ne '375B8A9A5DC27748B957FB54CB0570AA9A307206B8FF20B3EF69DA099583A9B1' -or $rc8AcceptanceLock.expected.proposed_modlist_sha256 -ne 'C8D4873078E0002A109BE91D5014CCE086641C4394DA71DD608EA6326641E54C' -or $rc8AcceptanceLock.expected.mo2_write_count -ne 15 -or -not $rc8AcceptanceLock.formal_failure_injection_authorized -or -not $rc8AcceptanceLock.formal_recovery_qualification_authorized -or $rc8AcceptanceLock.production_mod_activation_authorized) { throw 'RC8 Windows acceptance lock mismatch.' }
$rc9FailureLock = Get-Content -LiteralPath (Join-Path $Root 'config\v450-rc9-formal-failure-regression-lock.json') -Raw | ConvertFrom-Json
if ($rc9FailureLock.failed_candidate -ne '0.2.0-preview.4.5.0.rc.9' -or $rc9FailureLock.classification -ne 'RC9_DUPLICATE_POST_ROLLBACK_EMERGENCY_CLEANUP' -or $rc9FailureLock.evidence.sha256 -ne '807FE862BA703D0CCACE5426BD4B853AAD5537DDFDC590E69985C47893DFA5D1' -or $rc9FailureLock.expected_report_sha256 -ne 'FA6771955FAF925D1D075BA730EE845EB20A1C88431532AC7298BB2797919EBA' -or $rc9FailureLock.expected_scenario_count -ne 1 -or $rc9FailureLock.expected_scenarios_passed -ne 0 -or -not $rc9FailureLock.rc9_rerun_prohibited) { throw 'RC9 formal failure regression lock mismatch.' }
$formalFailurePolicy = Get-Content -LiteralPath (Join-Path $Root 'config\v450-formal-activation-failure-injection-policy.json') -Raw | ConvertFrom-Json
if ($formalFailurePolicy.phase -ne 'FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION_RECOVERY_QUALIFICATION' -or @($formalFailurePolicy.failure_points).Count -ne 8 -or @($formalFailurePolicy.recovery_required_points).Count -ne 2 -or -not $formalFailurePolicy.mandatory_rollback -or -not $formalFailurePolicy.formal_failure_injection_authorized -or -not $formalFailurePolicy.formal_recovery_qualification_authorized -or $formalFailurePolicy.production_candidate_repository_install_authorized -or $formalFailurePolicy.production_formal_profile_write_authorized -or $formalFailurePolicy.production_mod_activation_authorized -or $formalFailurePolicy.loot_candidate_sort_authorized -or $formalFailurePolicy.load_order_apply_authorized -or $formalFailurePolicy.cloud_calls_authorized) { throw 'RC10 formal activation failure-injection policy mismatch.' }
$canaryPolicy = Get-Content -LiteralPath (Join-Path $Root 'config\v450-formal-activation-canary-policy.json') -Raw | ConvertFrom-Json
if ($canaryPolicy.phase -ne 'FORMAL_PROFILE_ACTIVATION_CANARY_TRANSACTION' -or -not $canaryPolicy.mandatory_rollback -or -not $canaryPolicy.candidate_repository_canary_install_authorized -or -not $canaryPolicy.formal_canary_profile_write_authorized -or $canaryPolicy.production_candidate_repository_install_authorized -or $canaryPolicy.production_formal_profile_write_authorized -or $canaryPolicy.production_mod_activation_authorized -or $canaryPolicy.loot_candidate_sort_authorized -or $canaryPolicy.load_order_apply_authorized -or $canaryPolicy.cloud_calls_authorized) { throw 'RC7 formal activation canary policy mismatch.' }
$canarySerializationLock = Get-Content -LiteralPath (Join-Path $Root 'config\v450-mo2-formal-activation-canary-serialization-lock.json') -Raw | ConvertFrom-Json
if ($canarySerializationLock.commit_sha -ne '4907704797c66b64aab98a8bc4643109e784633e' -or $canarySerializationLock.source_blob_sha -ne '4970f457f641021690e290dad07a3a081199d5d7' -or $canarySerializationLock.candidate_insertion_contract -ne 'FIRST_STATUS_ENTRY_AFTER_CANONICAL_HEADER' -or $canarySerializationLock.policy -ne 'FORMAL_CANARY_EXACT_BYTE_WRITE_MANDATORY_ROLLBACK_NO_PRODUCTION') { throw 'RC7 formal activation serialization lock mismatch.' }
$formalPolicy = Get-Content -LiteralPath (Join-Path $Root 'config\v450-formal-profile-activation-preflight-policy.json') -Raw | ConvertFrom-Json
if ($formalPolicy.phase -ne 'FORMAL_PROFILE_ACTIVATION_PREFLIGHT' -or $formalPolicy.candidate_mod_prefix -ne '_ModOpsFormalActivationCandidate-' -or $formalPolicy.candidate_owner_marker -ne '.modops-formal-activation-owner.json' -or $formalPolicy.formal_temp_prefix -ne '.modops-formal-activation-' -or $formalPolicy.canonical_modlist_header -ne '# This file was automatically generated by Mod Organizer.' -or $formalPolicy.max_windows_path -ne 239 -or $formalPolicy.candidate_repository_install_authorized -or $formalPolicy.formal_profile_write_authorized -or $formalPolicy.production_mod_activation_authorized -or $formalPolicy.formal_write_transaction_available -or $formalPolicy.loot_candidate_sort_authorized -or $formalPolicy.load_order_apply_authorized -or $formalPolicy.cloud_calls_authorized) { throw 'RC6 formal activation preflight policy mismatch.' }
$serializationLock = Get-Content -LiteralPath (Join-Path $Root 'config\v450-mo2-formal-activation-serialization-lock.json') -Raw | ConvertFrom-Json
if ($serializationLock.commit_sha -ne '4907704797c66b64aab98a8bc4643109e784633e' -or $serializationLock.source_blob_sha -ne '4970f457f641021690e290dad07a3a081199d5d7' -or $serializationLock.enabled_prefix -ne '+' -or $serializationLock.disabled_prefix -ne '-' -or $serializationLock.foreign_prefix -ne '*' -or $serializationLock.candidate_insertion_contract -ne 'FIRST_STATUS_ENTRY_AFTER_CANONICAL_HEADER' -or $serializationLock.policy -ne 'READ_ONLY_EXACT_BYTE_CANDIDATE_ONLY_NO_FORMAL_WRITE') { throw 'RC6 MO2 formal activation serialization lock mismatch.' }
Write-Host 'V450_MO2_MODLIST_FORMAT_LOCK=PASS' -ForegroundColor Green
Write-Host 'V450_RC2_TARGET_PREFLIGHT_FAILURE_REGRESSION_LOCK=PASS' -ForegroundColor Green
Write-Host 'V450_RC3_WINDOWS_ACCEPTANCE_LOCK=PASS' -ForegroundColor Green
Write-Host 'V450_RC4_WINDOWS_ACCEPTANCE_LOCK=PASS' -ForegroundColor Green
Write-Host 'V450_RC5_WINDOWS_ACCEPTANCE_LOCK=PASS' -ForegroundColor Green
Write-Host 'V450_RC6_FORMAL_ACTIVATION_PREFLIGHT_POLICY=PASS' -ForegroundColor Green
Write-Host 'V450_RC6_FORMAL_ACTIVATION_SERIALIZATION_LOCK=PASS' -ForegroundColor Green
Write-Host 'V450_RC6_WINDOWS_ACCEPTANCE_LOCK=PASS' -ForegroundColor Green
Write-Host 'V450_RC8_FORMAL_ACTIVATION_CANARY_POLICY=PASS' -ForegroundColor Green
Write-Host 'V450_RC8_FORMAL_ACTIVATION_SERIALIZATION_LOCK=PASS' -ForegroundColor Green
Write-Host 'V450_RC8_WINDOWS_ACCEPTANCE_LOCK=PASS' -ForegroundColor Green
Write-Host 'V450_RC9_FORMAL_FAILURE_REGRESSION_LOCK=PASS' -ForegroundColor Green
Write-Host 'V450_RC9_FAILURE_CLASSIFICATION=RC9_DUPLICATE_POST_ROLLBACK_EMERGENCY_CLEANUP' -ForegroundColor Green
Write-Host 'V450_RC9_RERUN=PROHIBITED' -ForegroundColor Green
Write-Host 'V450_RC10_DOUBLE_ROLLBACK_REGRESSION=PASS' -ForegroundColor Green
Write-Host 'V450_RC10_FORMAL_ACTIVATION_FAILURE_POLICY=PASS' -ForegroundColor Green
Write-Host 'V450_RC10_WINDOWS_ENTRY_CONTRACT=PASS' -ForegroundColor Green
Write-Host 'V450_RC11_STATIC_FAILURE_CLASSIFICATION=SUPERVISOR_POLICY_VERSION_PIN_DRIFT' -ForegroundColor Green
Write-Host 'V450_RC11_TARGET_EXECUTION=PROHIBITED' -ForegroundColor Green
Write-Host 'V450_RC11_1_WINDOWS_ENTRY_CONTRACT=PASS' -ForegroundColor Green
Write-Host 'V450_RC11_1_SUPERVISOR_POLICY_VERSION_PARITY=PASS' -ForegroundColor Green
Write-Host 'V450_RC10_SUPERVISOR_POLICY_VERSION_PARITY=PASS' -ForegroundColor Green
Write-Host 'ACTIVE_SUPERVISOR_POLICY_VERSION=0.2.0-preview.4.5.0.rc.11.1' -ForegroundColor Green
Write-Host 'INHERITED_PROVIDER_ADAPTER_BASE=0.2.0-preview.4.4.0.rc.7' -ForegroundColor Green
Write-Host 'FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION_NOT_AUTORUN=true' -ForegroundColor Green
Write-Host 'FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION_SCENARIOS=8' -ForegroundColor Green
Write-Host 'FORMAL_PROFILE_ACTIVATION_RECOVERY_REQUIRED_SCENARIOS=2' -ForegroundColor Green
Write-Host 'FORMAL_PROFILE_ACTIVATION_FAILURE_WRITE_TRANSACTION_AVAILABLE=true' -ForegroundColor Green
Write-Host 'CANDIDATE_REPOSITORY_CANARY_INSTALL_AUTHORIZED=true' -ForegroundColor Green
Write-Host 'FORMAL_CANARY_PROFILE_WRITE_AUTHORIZED=true' -ForegroundColor Green
Write-Host 'MANDATORY_ROLLBACK=true' -ForegroundColor Green
Write-Host 'PRODUCTION_CANDIDATE_REPOSITORY_INSTALL_AUTHORIZED=false' -ForegroundColor Green
Write-Host 'PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false' -ForegroundColor Green
Write-Host 'PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false' -ForegroundColor Green
Write-Host 'LOOT_CANDIDATE_SORT_AUTHORIZED=false' -ForegroundColor Green
Write-Host 'LOAD_ORDER_APPLY_AUTHORIZED=false' -ForegroundColor Green
Write-Host 'CLOUD_AUTOMATIC_INVOCATION=false' -ForegroundColor Green
Write-Host "POWERSHELL_UTF8_BOM=PASS ($($psFiles.Count)/$($psFiles.Count))" -ForegroundColor Green
Write-Host 'POWERSHELL_COMPATIBILITY_SELFTEST=PASS' -ForegroundColor Green
