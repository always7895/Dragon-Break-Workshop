package entrycontract

import (
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

var unsafeForeachInBracket = regexp.MustCompile(`(?i)\bforeach\s*\([^\r\n)]*\bin\[`)

// ValidateRuntime checks Windows launchers without executing PowerShell.
func ValidateRuntime(root string) error {
	psContracts := map[string][]string{
		"scripts/Run-Supervisor-Self-Validation.ps1":  {"ModOpsSupervisor.exe", "run --plan", "SUPERVISOR_ARTIFACT_ZIP=", "MODOPS_V440_RC1_SUPERVISOR_PIPELINE=PASS", "CLOUD_AUTOMATIC_INVOCATION=false"},
		"scripts/Run-Automatic-Discovery.ps1":         {"ModOpsSupervisor.exe", "discover", "MODOPS_V440_RC1_AUTOMATIC_DISCOVERY=PASS", "CLOUD_CALLS_MADE=false"},
		"scripts/Run-Qualification-Matrix.ps1":        {"qualification-matrix", "MODOPS_V440_RC1_QUALIFICATION_MATRIX=PASS", "CLOUD_CALLS_MADE=false"},
		"scripts/Run-Provider-Mock-Qualification.ps1": {"provider-mock-qualify", "MODOPS_V440_RC1_PROVIDER_MOCK_QUALIFICATION=PASS", "CREDENTIAL_VALUES_READ=false"},
		"scripts/Run-Local-Model-Attestation.ps1":     {"attest-local-models", "MODOPS_V440_RC1_LOCAL_MODEL_ATTESTATION=PASS", "INFERENCE_CALLS_MADE=false"},
	}
	for rel, markers := range psContracts {
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(rel)))
		if err != nil {
			return fmt.Errorf("read %s: %w", rel, err)
		}
		if len(data) < 3 || !bytes.Equal(data[:3], []byte{0xEF, 0xBB, 0xBF}) {
			return fmt.Errorf("PowerShell UTF-8 BOM missing: %s", rel)
		}
		text := string(bytes.TrimPrefix(data, []byte{0xEF, 0xBB, 0xBF}))
		for _, marker := range markers {
			if !strings.Contains(text, marker) {
				return fmt.Errorf("%s marker missing: %s", rel, marker)
			}
		}
		if unsafeForeachInBracket.MatchString(text) {
			return fmt.Errorf("PowerShell foreach grammar hazard: %s", rel)
		}
		for _, forbidden := range []string{"New-DeterministicEvidenceZip", "ZipArchiveMode", "Compress-Archive"} {
			if strings.Contains(text, forbidden) && strings.Contains(rel, "Supervisor-Self-Validation") {
				return fmt.Errorf("self-validation wrapper contains deprecated duplicate ZIP path: %s", forbidden)
			}
		}
	}

	cmds := map[string][]string{
		"Verify-Package.cmd":                                                      {"package-verify"},
		"Run-PowerShell-Compatibility-SelfTest.cmd":                               {"Test-PowerShell-Compatibility.ps1"},
		"Run-v440-RC7-RC5-Windows-Parent-Verify.cmd":                              {"v440-rc5-windows-parent-verify"},
		"Run-v440-RC7-Permanent-Install-Qualification.cmd":                        {"v440-permanent-install-qualification"},
		"Run-v440-RC7-Permanent-Install-Preview.cmd":                              {"v440-permanent-install-preview"},
		"Run-v440-RC7-Permanent-Install.cmd":                                      {"v440-permanent-install"},
		"Run-v440-RC7-Permanent-Uninstall.cmd":                                    {"v440-permanent-uninstall"},
		"Run-v440-RC7-Permanent-Recover.cmd":                                      {"v440-permanent-recover"},
		"Start-Here-v440-RC7.cmd":                                                 {"Verify-Package.cmd", "Run-PowerShell-Compatibility-SelfTest.cmd", "Run-v440-RC7-RC5-Windows-Parent-Verify.cmd", "PERMANENT_INSTALL_QUALIFICATION_NOT_AUTORUN=true", "PRODUCTION_PERMANENT_INSTALL_REQUIRES_QUALIFICATION_ARTIFACT=true", "FORMAL_PROFILE_WRITE_AUTHORIZED=false", "MOD_ACTIVATION_AVAILABLE=false"},
		"Run-v450-RC5-RC1-Installer-Failure-Regression-Verify.cmd":                {"v450-rc1-installer-failure-regression-verify", "V450_RC1_INSTALLER_FAILURE_REGRESSION"},
		"Run-v450-RC5-RC2-Target-Preflight-Failure-Regression-Verify.cmd":         {"v450-rc2-target-preflight-failure-regression-verify", "V450_RC2_TARGET_PREFLIGHT_FAILURE_REGRESSION"},
		"Run-v450-RC5-RC3-Windows-Parent-Verify.cmd":                              {"v450-rc3-windows-parent-verify", "V450_RC3_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC5-RC4-Windows-Parent-Verify.cmd":                              {"v450-rc4-windows-parent-verify", "V450_RC4_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC5-V440-Final-Parent-Verify.cmd":                               {"v450-v440-final-parent-verify", "V440_FINAL_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC5-Activation-Failure-Injection.cmd":                           {"v450-activation-failure-injection", "MODOPS_V450_RC5_ACTIVATION_FAILURE_INJECTION"},
		"Start-Here-v450-RC5.cmd":                                                 {"Verify-Package.cmd", "Run-PowerShell-Compatibility-SelfTest.cmd", "Run-v450-RC5-RC1-Installer-Failure-Regression-Verify.cmd", "Run-v450-RC5-RC2-Target-Preflight-Failure-Regression-Verify.cmd", "Run-v450-RC5-V440-Final-Parent-Verify.cmd", "Run-v450-RC5-RC3-Windows-Parent-Verify.cmd", "Run-v450-RC5-RC4-Windows-Parent-Verify.cmd", "ACTIVATION_FAILURE_INJECTION_NOT_AUTORUN=true", "ACTIVATION_FAILURE_INJECTION_SCENARIOS=8", "ACTIVATION_RECOVERY_REQUIRED_SCENARIOS=2", "FORMAL_PROFILE_WRITE_AUTHORIZED=false", "PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false", "LOOT_CANDIDATE_SORT_AUTHORIZED=false", "LOAD_ORDER_APPLY_AUTHORIZED=false"},
		"Run-v450-RC6-RC1-Installer-Failure-Regression-Verify.cmd":                {"v450-rc1-installer-failure-regression-verify", "V450_RC1_INSTALLER_FAILURE_REGRESSION"},
		"Run-v450-RC6-RC2-Target-Preflight-Failure-Regression-Verify.cmd":         {"v450-rc2-target-preflight-failure-regression-verify", "V450_RC2_TARGET_PREFLIGHT_FAILURE_REGRESSION"},
		"Run-v450-RC6-RC3-Windows-Parent-Verify.cmd":                              {"v450-rc3-windows-parent-verify", "V450_RC3_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC6-RC4-Windows-Parent-Verify.cmd":                              {"v450-rc4-windows-parent-verify", "V450_RC4_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC6-RC5-Windows-Parent-Verify.cmd":                              {"v450-rc5-windows-parent-verify", "V450_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC6-V440-Final-Parent-Verify.cmd":                               {"v450-v440-final-parent-verify", "V440_FINAL_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC6-Formal-Profile-Activation-Preflight.cmd":                    {"v450-formal-profile-activation-preflight", "MODOPS_V450_RC6_FORMAL_PROFILE_ACTIVATION_PREFLIGHT"},
		"Start-Here-v450-RC6.cmd":                                                 {"Verify-Package.cmd", "Run-PowerShell-Compatibility-SelfTest.cmd", "Run-v450-RC6-RC1-Installer-Failure-Regression-Verify.cmd", "Run-v450-RC6-RC2-Target-Preflight-Failure-Regression-Verify.cmd", "Run-v450-RC6-V440-Final-Parent-Verify.cmd", "Run-v450-RC6-RC3-Windows-Parent-Verify.cmd", "Run-v450-RC6-RC4-Windows-Parent-Verify.cmd", "Run-v450-RC6-RC5-Windows-Parent-Verify.cmd", "FORMAL_PROFILE_ACTIVATION_PREFLIGHT_NOT_AUTORUN=true", "FORMAL_ACTIVATION_TRANSACTION_CANDIDATE=READ_ONLY", "CANDIDATE_REPOSITORY_INSTALL_AUTHORIZED=false", "FORMAL_PROFILE_WRITE_AUTHORIZED=false", "PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false", "FORMAL_WRITE_TRANSACTION_AVAILABLE=false", "LOOT_CANDIDATE_SORT_AUTHORIZED=false", "LOAD_ORDER_APPLY_AUTHORIZED=false"},
		"Run-v450-RC8-RC1-Installer-Failure-Regression-Verify.cmd":                {"v450-rc1-installer-failure-regression-verify", "V450_RC1_INSTALLER_FAILURE_REGRESSION"},
		"Run-v450-RC8-RC2-Target-Preflight-Failure-Regression-Verify.cmd":         {"v450-rc2-target-preflight-failure-regression-verify", "V450_RC2_TARGET_PREFLIGHT_FAILURE_REGRESSION"},
		"Run-v450-RC8-RC3-Windows-Parent-Verify.cmd":                              {"v450-rc3-windows-parent-verify", "V450_RC3_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC8-RC4-Windows-Parent-Verify.cmd":                              {"v450-rc4-windows-parent-verify", "V450_RC4_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC8-RC5-Windows-Parent-Verify.cmd":                              {"v450-rc5-windows-parent-verify", "V450_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC8-RC6-Windows-Parent-Verify.cmd":                              {"v450-rc6-windows-parent-verify", "V450_RC6_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC8-RC7-Canary-Failure-Regression-Verify.cmd":                   {"v450-rc7-canary-failure-regression-verify", "V450_RC7_FORMAL_CANARY_FAILURE_REGRESSION"},
		"Run-v450-RC8-V440-Final-Parent-Verify.cmd":                               {"v450-v440-final-parent-verify", "V440_FINAL_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC8-Formal-Profile-Activation-Canary.cmd":                       {"v450-formal-profile-activation-canary", "MODOPS_V450_RC8_FORMAL_PROFILE_ACTIVATION_CANARY"},
		"Run-v450-RC8-Formal-Profile-Activation-Recover.cmd":                      {"v450-formal-profile-activation-recover", "Emergency recovery only"},
		"Start-Here-v450-RC8.cmd":                                                 {"Verify-Package.cmd", "Run-PowerShell-Compatibility-SelfTest.cmd", "Run-v450-RC8-RC6-Windows-Parent-Verify.cmd", "Run-v450-RC8-RC7-Canary-Failure-Regression-Verify.cmd", "FORMAL_PROFILE_ACTIVATION_CANARY_NOT_AUTORUN=true", "CANDIDATE_REPOSITORY_CANARY_INSTALL_AUTHORIZED=true", "FORMAL_CANARY_PROFILE_WRITE_AUTHORIZED=true", "MANDATORY_ROLLBACK=true", "PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false", "PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false", "LOOT_CANDIDATE_SORT_AUTHORIZED=false", "LOAD_ORDER_APPLY_AUTHORIZED=false"},
		"Run-v450-RC10-RC8-Windows-Parent-Verify.cmd":                             {"v450-rc8-windows-parent-verify", "V450_RC8_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC10-RC9-Formal-Failure-Regression-Verify.cmd":                  {"v450-rc9-formal-failure-regression-verify", "V450_RC9_FORMAL_FAILURE_REGRESSION"},
		"Run-v450-RC10-Formal-Profile-Activation-Failure-Injection.cmd":           {"v450-formal-profile-activation-failure-injection", "MODOPS_V450_RC10_FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION"},
		"Run-v450-RC10-Formal-Profile-Activation-Failure-Recover.cmd":             {"v450-formal-profile-activation-failure-recover", "Emergency recovery only"},
		"Start-Here-v450-RC10.cmd":                                                {"Verify-Package.cmd", "Run-PowerShell-Compatibility-SelfTest.cmd", "Run-v450-RC10-RC8-Windows-Parent-Verify.cmd", "Run-v450-RC10-RC9-Formal-Failure-Regression-Verify.cmd", "V450_RC9_RERUN=PROHIBITED", "V450_RC10_DOUBLE_ROLLBACK_REGRESSION=PASS", "FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION_NOT_AUTORUN=true", "FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION_SCENARIOS=8", "FORMAL_PROFILE_ACTIVATION_RECOVERY_REQUIRED_SCENARIOS=2", "PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false", "PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false", "LOOT_CANDIDATE_SORT_AUTHORIZED=false", "LOAD_ORDER_APPLY_AUTHORIZED=false"},
		"Run-v450-RC11.1-RC11-Static-Failure-Regression-Verify.cmd":               {"v450-rc11-static-failure-regression-verify", "V450_RC11_STATIC_FAILURE_REGRESSION"},
		"Run-v450-RC11.1-RC10-Windows-Parent-Verify.cmd":                          {"v450-rc10-windows-parent-verify", "V450_RC10_WINDOWS_ACCEPTANCE_PARENT_LOCK"},
		"Run-v450-RC11.1-Formal-Profile-Activation-Commit-Path-Qualification.cmd": {"v450-formal-profile-activation-commit-path-qualify", "MODOPS_V450_RC11_1_FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION"},
		"Start-Here-v450-RC11.1.cmd":                                              {"Verify-Package.cmd", "Run-PowerShell-Compatibility-SelfTest.cmd", "Run-v450-RC11.1-RC11-Static-Failure-Regression-Verify.cmd", "Run-v450-RC11.1-RC10-Windows-Parent-Verify.cmd", "V450_RC11_STATIC_FAILURE_CLASSIFICATION=SUPERVISOR_POLICY_VERSION_PIN_DRIFT", "V450_RC11_TARGET_EXECUTION=PROHIBITED", "V450_RC10_RERUN=PROHIBITED", "RECOVERY_RERUN=PROHIBITED", "SYNTHETIC_CANDIDATE_RERUN=PROHIBITED", "MODLIST_RERUN=PROHIBITED", "FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION_NOT_AUTORUN=true", "PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false", "MOD_ACTIVATION=false", "PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false", "LOOT_CANDIDATE_SORT_AUTHORIZED=false", "LOAD_ORDER_APPLY_AUTHORIZED=false", "CLOUD_AUTOMATIC_INVOCATION=false"},
		"Run-v450-RC12-DEV1-Authorization-Gate-Preflight.cmd":                     {"v450-production-formal-profile-write-authorization-gate-preflight", "MODOPS_V450_RC12_DEV1_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_BLOCKED_PENDING_EVENT62"},
		"Start-Here-v450-RC12-DEV1.cmd":                                           {"Verify-Package.cmd", "Run-PowerShell-Compatibility-SelfTest.cmd", "Run-v450-RC11.1-RC11-Static-Failure-Regression-Verify.cmd", "Run-v450-RC11.1-RC10-Windows-Parent-Verify.cmd", "Run-v450-RC12-DEV1-Authorization-Gate-Preflight.cmd", "V450_RC12_DEV1_GATE_STATUS=BLOCKED_PENDING_EVENT62", "V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false", "HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false", "PRODUCTION_COMMIT_COMMAND_AVAILABLE=false", "PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false", "MOD_ACTIVATION=false", "PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false", "LOOT_CANDIDATE_SORT_AUTHORIZED=false", "LOAD_ORDER_APPLY_AUTHORIZED=false", "CLOUD_AUTOMATIC_INVOCATION=false"},
		"Run-v450-RC12-DEV2-Event62-Evidence-Verify.cmd":                          {"v450-rc11.1-event62-acceptance-evidence-verify", "MODOPS_V450_RC12_DEV2_RC11_1_EVENT62_ACCEPTANCE_EVIDENCE_VERIFY=PASS_VERIFIED_NOT_SEALED"},
		"Run-v450-RC12-DEV2-Authorization-Gate-Preflight.cmd":                     {"v450-production-formal-profile-write-authorization-gate-preflight", "MODOPS_V450_RC12_DEV2_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_BLOCKED_PENDING_EVENT62"},
		"Start-Here-v450-RC12-DEV2.cmd":                                           {"Verify-Package.cmd", "Run-PowerShell-Compatibility-SelfTest.cmd", "Run-v450-RC11.1-RC11-Static-Failure-Regression-Verify.cmd", "Run-v450-RC11.1-RC10-Windows-Parent-Verify.cmd", "Run-v450-RC12-DEV2-Authorization-Gate-Preflight.cmd", "V450_RC12_DEV2_GATE_STATUS=BLOCKED_PENDING_EVENT62", "EVENT62_EVIDENCE_VERIFICATION_NOT_AUTORUN=true", "RC11_1_QUALIFICATION_RERUN_FROM_RC12=PROHIBITED", "V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false", "HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false", "PRODUCTION_COMMIT_COMMAND_AVAILABLE=false", "PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false", "MOD_ACTIVATION=false", "PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false", "LOOT_CANDIDATE_SORT_AUTHORIZED=false", "LOAD_ORDER_APPLY_AUTHORIZED=false", "CLOUD_AUTOMATIC_INVOCATION=false"},
		"Run-v440-RC1-Supervisor-Self-Validation.cmd":                             {"Run-Supervisor-Self-Validation.ps1", "MODOPS_V440_RC1_SUPERVISOR_PIPELINE"},
		"Run-v440-RC1-Automatic-Discovery.cmd":                                    {"Run-Automatic-Discovery.ps1", "MODOPS_V440_RC1_AUTOMATIC_DISCOVERY"},
		"Run-v440-RC1-Qualification-Matrix.cmd":                                   {"Run-Qualification-Matrix.ps1", "MODOPS_V440_RC1_QUALIFICATION_MATRIX"},
		"Run-v440-RC1-Provider-Mock-Qualification.cmd":                            {"Run-Provider-Mock-Qualification.ps1", "MODOPS_V440_RC1_PROVIDER_MOCK_QUALIFICATION"},
		"Run-v440-RC1-Supervisor-Plan-Validate.cmd":                               {"Validate-Supervisor-Plan.ps1"},
		"Run-v440-RC1-Local-Model-Attestation.cmd":                                {"Run-Local-Model-Attestation.ps1", "MODOPS_V440_RC1_LOCAL_MODEL_ATTESTATION"},
	}

	for rel, markers := range cmds {
		data, err := os.ReadFile(filepath.Join(root, rel))
		if err != nil {
			return fmt.Errorf("read %s: %w", rel, err)
		}
		if bytes.IndexByte(data, 0) >= 0 || bytes.IndexByte(data, 0x0B) >= 0 {
			return fmt.Errorf("%s contains prohibited control bytes", rel)
		}
		text := string(data)
		for _, marker := range markers {
			if !strings.Contains(text, marker) {
				return fmt.Errorf("%s marker missing: %s", rel, marker)
			}
		}
		if !strings.Contains(text, "%~dp0.") || !strings.Contains(text, "set \"RC=%ERRORLEVEL%\"") {
			return fmt.Errorf("%s root/errorlevel contract missing", rel)
		}
	}

	return filepath.WalkDir(filepath.Join(root, "scripts"), func(path string, d os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		if d.IsDir() || !strings.EqualFold(filepath.Ext(path), ".ps1") {
			return nil
		}
		data, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		if len(data) < 3 || !bytes.Equal(data[:3], []byte{0xEF, 0xBB, 0xBF}) {
			return fmt.Errorf("PowerShell UTF-8 BOM missing: %s", path)
		}
		if unsafeForeachInBracket.Match(bytes.TrimPrefix(data, []byte{0xEF, 0xBB, 0xBF})) {
			return fmt.Errorf("PowerShell foreach grammar hazard: %s", path)
		}
		return nil
	})
}
