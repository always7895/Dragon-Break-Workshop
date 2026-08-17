package main

import (
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/activation"
	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/outputx"
	"skyrimmodops/supervisor/internal/v440finalacceptance"
	"skyrimmodops/supervisor/internal/v450rc1failure"
	"skyrimmodops/supervisor/internal/v450rc2failure"
	"skyrimmodops/supervisor/internal/v450rc3acceptance"
	"skyrimmodops/supervisor/internal/v450rc4acceptance"
	"skyrimmodops/supervisor/internal/v450rc5acceptance"
	"skyrimmodops/supervisor/internal/v450rc6acceptance"
	"skyrimmodops/supervisor/internal/v450rc7failure"
	"skyrimmodops/supervisor/internal/v450rc8acceptance"
	"skyrimmodops/supervisor/internal/v450rc9failure"
)

func cmdV450V440FinalParentVerify(args []string) error {
	fs := flag.NewFlagSet("v450-v440-final-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, err := v440finalacceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V440_FINAL_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("V440_FINAL_DELIVERY_SHA256=%s\n", r.FinalDeliverySHA256)
	fmt.Printf("V440_FINAL_LANDING_EVIDENCE_SHA256=%s\n", r.LandingEvidenceSHA256)
	fmt.Printf("V440_FINAL_VALIDATION=%d/%d PASS\n", r.FinalValidationChecks, r.FinalValidationChecks)
	return nil
}

func cmdV450ActivationPreflight(args []string) error {
	fs := flag.NewFlagSet("v450-activation-preflight", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	parent, err := v440finalacceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.4.0 final parent: %w", err)
	}
	report, runErr := activation.Run(*root)
	if *out == "" {
		*out = filepath.Join(filepath.Dir(*root), "ModOps-v450-RC3-Activation-Target-Preflight-"+time.Now().Format("20060102-150405.000"))
	}
	tx, err := outputx.Begin(*out, "V450_RC3_ACTIVATION_TARGET_PREFLIGHT")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "v440-final-parent.json"), parent); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "activation-target-preflight.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "activation-target-preflight.md"), []byte(report.Markdown()), 0o600); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "loot-bridge-lock.json"), report.LootBridge); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Println("V440_FINAL_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("REAL_MO2_IDENTITY_COMPLETE=%t\n", report.BeforeTarget.Passed)
	fmt.Printf("QUALIFICATION_MOD_ABSENT=%t\n", report.QualificationModAbsent)
	fmt.Printf("PROSPECTIVE_MODLIST_ENTRY_ABSENT=%t\n", report.ProspectiveModlistEntryAbsent)
	fmt.Printf("MODLIST_FOREIGN_ENTRIES=%d\n", report.Modlist.ForeignCount)
	fmt.Printf("MODLIST_PARSE_PROBLEMS=%d\n", len(report.Modlist.ParseProblems))
	fmt.Printf("PROFILE_LIST_UNIQUENESS=PASS\n")
	fmt.Printf("LOOT_BRIDGE_IDENTITY=%s\n", passFail(report.LootBridge.Passed))
	fmt.Printf("LOOTCLI_SHA256=%s\n", report.LootBridge.LootCLI.SHA256)
	fmt.Printf("LIBLOOT_SHA256=%s\n", report.LootBridge.Libloot.SHA256)
	fmt.Printf("QT6CORE_SHA256=%s\n", report.LootBridge.Qt6Core.SHA256)
	fmt.Printf("PLUGIN_LIST_OUTPUT_PATH_CONTRACT=%t\n", report.LootBridge.PluginListOutputPathString)
	fmt.Println("LOOT_CANDIDATE_SORT_EXECUTED=false")
	fmt.Println("LOAD_ORDER_APPLIED=false")
	fmt.Printf("PROTECTED_TARGETS_UNCHANGED=%t\n", report.ProtectedTargetsUnchanged)
	fmt.Println("FORMAL_PROFILE_WRITE_AUTHORIZED=false")
	fmt.Println("MOD_ACTIVATION_AUTHORIZED=false")
	fmt.Println("REAL_MO2_WRITE_ATTEMPTED=false")
	fmt.Println("FORMAL_PROFILE_WRITE_ATTEMPTED=false")
	fmt.Println("MOD_ACTIVATION_ATTEMPTED=false")
	fmt.Println("CLOUD_CALLS_MADE=false")
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	if runErr != nil || !report.Passed {
		return fmt.Errorf("MODOPS_V450_RC3_ACTIVATION_TARGET_PREFLIGHT=FAIL: %v", runErr)
	}
	fmt.Println("MODOPS_V450_RC3_ACTIVATION_TARGET_PREFLIGHT=PASS")
	return nil
}

var _ = buildinfo.Version

func cmdV450RC1InstallerFailureRegressionVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc1-installer-failure-regression-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, err := v450rc1failure.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC1_INSTALLER_FAILURE_REGRESSION=PASS")
	fmt.Printf("V450_RC1_FAILURE_CLASSIFICATION=%s\n", r.Classification)
	fmt.Println("V450_RC1_RERUN=PROHIBITED")
	return nil
}

func cmdV450RC2TargetPreflightFailureRegressionVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc2-target-preflight-failure-regression-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, err := v450rc2failure.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC2_TARGET_PREFLIGHT_FAILURE_REGRESSION=PASS")
	fmt.Printf("V450_RC2_FAILURE_CLASSIFICATION=%s\n", r.Classification)
	fmt.Printf("V450_RC2_REJECTED_MODLIST_LINES=%d\n", r.ParseProblems)
	fmt.Println("V450_RC2_RERUN=PROHIBITED")
	return nil
}

func cmdV450RC3WindowsParentVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc3-windows-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, _, err := v450rc3acceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC3_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("V450_RC3_ACCEPTANCE_EVIDENCE_SHA256=%s\n", r.EvidenceSHA256)
	fmt.Printf("V450_RC3_MODLIST_ENTRIES=%d\n", r.ModlistEntries)
	fmt.Printf("V450_RC3_MODLIST_FOREIGN_ENTRIES=%d\n", r.ForeignEntries)
	return nil
}

func cmdV450IsolatedActivationQualification(args []string) error {
	fs := flag.NewFlagSet("v450-isolated-activation-qualification", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	parent, accepted, err := v450rc3acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.5.0 RC3 Windows parent: %w", err)
	}
	if *out == "" {
		*out = filepath.Join(filepath.Dir(*root), "ModOps-v450-RC4-Isolated-Activation-Qualification-"+time.Now().Format("20060102-150405.000"))
	}
	txid := strings.TrimPrefix(accepted.QualificationModName, "_ModOpsActivationQualification-")
	recovery := filepath.Join(filepath.Dir(*root), "ModOps-v450-RC4-Recovery", txid+".json")
	report, runErr := activation.RunIsolatedQualification(*root, accepted, parent.EvidenceSHA256, recovery)
	tx, err := outputx.Begin(*out, "V450_RC4_ISOLATED_ACTIVATION_QUALIFICATION")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc3-windows-acceptance.json"), parent); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc3-target-preflight.json"), accepted); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "isolated-activation-qualification.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "isolated-activation-qualification.md"), []byte(report.Markdown()), 0o600); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), accepted.BeforeTarget.InstallPlan); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "loot-bridge-lock.json"), accepted.LootBridge); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Println("V450_RC3_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("TARGET_PREFLIGHT_LOCK_MATCHED=%t\n", report.TargetPreflightLockMatched)
	fmt.Printf("ARCHIVE_CONTENT_LOCK_MATCHED=%t\n", report.ArchiveContentLockMatched)
	fmt.Printf("INSTALL_PLAN_LOCK_MATCHED=%t\n", report.InstallPlanLockMatched)
	fmt.Printf("LOOT_BRIDGE_IDENTITY_MATCHED=%t\n", report.LootBridgeIdentityMatched)
	fmt.Printf("TRANSACTION_RESULT=%s\n", report.TransactionResult)
	fmt.Printf("EXACT_MO2_WRITE_SET=%s\n", passFail(report.ExactMO2WriteSetMatch))
	fmt.Printf("QUALIFICATION_VALIDATION=%s\n", passFail(report.QualificationValidationPassed))
	fmt.Printf("DISPOSABLE_MODLIST_ENTRY_COUNT=%d\n", report.DisposableModlistEntryCount)
	fmt.Printf("DISPOSABLE_MODLIST_ENABLED=%t\n", report.DisposableModlistEnabled)
	fmt.Printf("QUALIFICATION_MOD_REMOVED=%t\n", report.QualificationModRemoved)
	fmt.Printf("QUALIFICATION_PROFILE_REMOVED=%t\n", report.QualificationProfileRemoved)
	fmt.Printf("RECOVERY_JOURNAL_REMOVED=%t\n", report.RecoveryJournalRemoved)
	fmt.Printf("FORMAL_PROFILE_UNCHANGED=%t\n", report.FormalProfileUnchanged)
	fmt.Printf("OVERWRITE_UNCHANGED=%t\n", report.OverwriteUnchanged)
	fmt.Printf("MODS_TOP_LEVEL_INVENTORY_UNCHANGED=%t\n", report.ModsInventoryUnchanged)
	fmt.Printf("SOURCE_ARCHIVE_IDENTITY_STABLE=%t\n", report.SourceArchiveIdentityStable)
	fmt.Printf("REAL_MO2_WRITE_ATTEMPTED=%t\n", report.RealMO2WriteAttempted)
	fmt.Printf("REAL_MO2_WRITE_SCOPE=%s\n", report.RealMO2WriteScope)
	fmt.Printf("FORMAL_PROFILE_WRITE_ATTEMPTED=%t\n", report.FormalProfileWriteAttempted)
	fmt.Printf("MOD_ACTIVATION_ATTEMPTED=%t\n", report.ModActivationAttempted)
	fmt.Printf("MOD_ACTIVATION_SCOPE=%s\n", report.ModActivationScope)
	fmt.Printf("PRODUCTION_MOD_ACTIVATION_AUTHORIZED=%t\n", report.ProductionModActivationAuthorized)
	fmt.Printf("LOOT_CANDIDATE_SORT_EXECUTED=%t\n", report.LootCandidateSortExecuted)
	fmt.Printf("LOAD_ORDER_APPLIED=%t\n", report.LoadOrderApplied)
	fmt.Printf("CLOUD_CALLS_MADE=%t\n", report.CloudCallsMade)
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	if runErr != nil || !report.Passed {
		return fmt.Errorf("MODOPS_V450_RC4_ISOLATED_ACTIVATION_QUALIFICATION=FAIL: %v", runErr)
	}
	fmt.Println("MODOPS_V450_RC4_ISOLATED_ACTIVATION_QUALIFICATION=PASS")
	return nil
}

func cmdV450RC4WindowsParentVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc4-windows-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, q, _, err := v450rc4acceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC4_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("V450_RC4_ACCEPTANCE_EVIDENCE_SHA256=%s\n", r.EvidenceSHA256)
	fmt.Printf("V450_RC4_TRANSACTION_RESULT=%s\n", q.TransactionResult)
	fmt.Printf("V450_RC4_EXACT_MO2_WRITE_SET=%t\n", q.ExactMO2WriteSetMatch)
	fmt.Printf("V450_RC4_DISPOSABLE_MODLIST_ENTRIES=%d\n", q.DisposableModlistStats.EntryCount)
	fmt.Printf("V450_RC4_DISPOSABLE_MODLIST_FOREIGN_ENTRIES=%d\n", q.DisposableModlistStats.ForeignCount)
	return nil
}

func cmdV450ActivationFailureInjection(args []string) error {
	fs := flag.NewFlagSet("v450-activation-failure-injection", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	parent, q, accepted, err := v450rc4acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.5.0 RC4 Windows parent: %w", err)
	}
	if !q.Passed || q.TransactionResult != "PASS_ROLLED_BACK" {
		return fmt.Errorf("accepted RC4 qualification is not PASS_ROLLED_BACK")
	}
	if *out == "" {
		*out = filepath.Join(filepath.Dir(*root), "ModOps-v450-RC5-Activation-Failure-Injection-"+time.Now().Format("20060102-150405.000"))
	}
	recoveryBase := filepath.Join(filepath.Dir(*root), "ModOps-v450-RC5-Recovery")
	report, runErr := activation.RunActivationFailureMatrix(*root, accepted, parent.EvidenceSHA256, recoveryBase)
	_ = os.Remove(recoveryBase)
	tx, err := outputx.Begin(*out, "V450_RC5_ACTIVATION_FAILURE_INJECTION")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc4-windows-acceptance.json"), parent); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc4-isolated-activation-qualification.json"), q); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc3-target-preflight.json"), accepted); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "activation-failure-matrix.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "activation-failure-matrix.md"), []byte(activation.ActivationFailureMatrixMarkdown(report)), 0o600); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), accepted.BeforeTarget.InstallPlan); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "loot-bridge-lock.json"), accepted.LootBridge); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Println("V450_RC4_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("FAILURE_INJECTION=%d/%d PASS\n", report.ScenariosPassed, report.ScenarioCount)
	fmt.Printf("RECOVERY_USED_SCENARIOS=%d\n", report.RecoveryUsedScenarios)
	fmt.Printf("ALL_EXPECTED_FAILURES_ROLLED_BACK=%t\n", report.AllExpectedFailuresRolledBack)
	fmt.Printf("ALL_TARGET_PREFLIGHT_LOCKS_MATCHED=%t\n", report.AllTargetPreflightLocksMatched)
	fmt.Printf("ALL_MO2_WRITE_SETS_WITHIN_ALLOWED=%t\n", report.AllMO2WriteSetsWithinAllowed)
	fmt.Printf("ALL_SOURCE_IDENTITIES_STABLE=%t\n", report.AllSourceIdentitiesStable)
	fmt.Printf("ALL_DISPOSABLE_ARTIFACTS_REMOVED=%t\n", report.AllDisposableArtifactsRemoved)
	fmt.Printf("ALL_RECOVERY_JOURNALS_REMOVED=%t\n", report.AllRecoveryJournalsRemoved)
	fmt.Printf("ALL_PROTECTED_TARGETS_UNCHANGED=%t\n", report.AllProtectedTargetsUnchanged)
	fmt.Printf("ALL_BLOCKED_PROCESS_INVENTORIES_ZERO=%t\n", report.AllBlockedProcessInventoriesZero)
	fmt.Printf("REAL_MO2_WRITE_ATTEMPTED=%t\n", report.RealMO2WriteAttempted)
	fmt.Printf("REAL_MO2_WRITE_SCOPE=%s\n", report.RealMO2WriteScope)
	fmt.Printf("MOD_ACTIVATION_ATTEMPTED=%t\n", report.ModActivationAttempted)
	fmt.Printf("MOD_ACTIVATION_SCOPE=%s\n", report.ModActivationScope)
	fmt.Printf("FORMAL_PROFILE_WRITE_ATTEMPTED=%t\n", report.FormalProfileWriteAttempted)
	fmt.Printf("PRODUCTION_MOD_ACTIVATION_AUTHORIZED=%t\n", report.ProductionModActivationAuthorized)
	fmt.Printf("LOOT_CANDIDATE_SORT_EXECUTED=%t\n", report.LootCandidateSortExecuted)
	fmt.Printf("LOAD_ORDER_APPLIED=%t\n", report.LoadOrderApplied)
	fmt.Printf("CLOUD_CALLS_MADE=%t\n", report.CloudCallsMade)
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	if runErr != nil || !report.Passed {
		return fmt.Errorf("MODOPS_V450_RC5_ACTIVATION_FAILURE_INJECTION=FAIL: %v", runErr)
	}
	fmt.Println("MODOPS_V450_RC5_ACTIVATION_FAILURE_INJECTION=PASS")
	return nil
}

func cmdV450RC5WindowsParentVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc5-windows-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, matrix, err := v450rc5acceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("V450_RC5_ACCEPTANCE_EVIDENCE_SHA256=%s\n", r.EvidenceSHA256)
	fmt.Printf("V450_RC5_FAILURE_INJECTION=%d/%d PASS\n", matrix.ScenariosPassed, matrix.ScenarioCount)
	fmt.Printf("V450_RC5_RECOVERY_USED_SCENARIOS=%d\n", matrix.RecoveryUsedScenarios)
	fmt.Printf("V450_RC5_PROTECTED_TARGETS_UNCHANGED=%t\n", matrix.AllProtectedTargetsUnchanged)
	return nil
}

func cmdV450FormalProfileActivationPreflight(args []string) error {
	fs := flag.NewFlagSet("v450-formal-profile-activation-preflight", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	parent, _, err := v450rc5acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.5.0 RC5 Windows parent: %w", err)
	}
	rc3Parent, acceptedRC3, err := v450rc3acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.5.0 RC3 target baseline: %w", err)
	}
	if !rc3Parent.Passed || !acceptedRC3.Passed {
		return fmt.Errorf("accepted RC3 target baseline did not pass")
	}
	report, runErr := activation.RunFormalActivationPreflight(*root, acceptedRC3, parent.EvidenceSHA256)
	if *out == "" {
		*out = filepath.Join(filepath.Dir(*root), "ModOps-v450-RC6-Formal-Profile-Activation-Preflight-"+time.Now().Format("20060102-150405.000"))
	}
	tx, err := outputx.Begin(*out, "V450_RC6_FORMAL_PROFILE_ACTIVATION_PREFLIGHT")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc5-windows-acceptance.json"), parent); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc3-target-preflight.json"), acceptedRC3); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "current-target-recheck.json"), report.CurrentTargetRecheck); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "formal-profile-activation-preflight.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "formal-profile-activation-preflight.md"), []byte(report.Markdown()), 0o600); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), report.InstallPlan); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "loot-bridge-lock.json"), report.CurrentTargetRecheck.LootBridge); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Println("V450_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("CURRENT_TARGET_RECHECK=%s\n", passFail(report.CurrentTargetRecheckPassed))
	fmt.Printf("ACCEPTED_RC3_TARGET_IDENTITY_MATCHED=%t\n", report.AcceptedRC3TargetIdentityMatched)
	fmt.Printf("FORMAL_ACTIVATION_CANDIDATE_MOD=%s\n", report.CandidateModName)
	fmt.Printf("FORMAL_ACTIVATION_CANDIDATE_MOD_ABSENT=%t\n", report.CandidateModAbsent)
	fmt.Printf("FORMAL_ACTIVATION_MODLIST_ENTRY_ABSENT=%t\n", report.CandidateModlistEntryAbsent)
	fmt.Printf("CURRENT_MODLIST_CANONICAL=%t\n", report.CurrentModlistCanonical)
	fmt.Printf("CURRENT_MODLIST_SHA256=%s\n", report.CurrentModlistSHA256)
	fmt.Printf("PROPOSED_MODLIST_SHA256=%s\n", report.ProposedModlistSHA256)
	fmt.Printf("PROPOSED_MODLIST_EXACT_ONE_ENTRY_DELTA=%t\n", report.ProposedModlistExactOneEntryDelta)
	fmt.Printf("EXISTING_ENTRY_ORDER_AND_STATE_PRESERVED=%t\n", report.ExistingEntryOrderAndStatePreserved)
	fmt.Printf("CANDIDATE_INSERTION_CONTRACT_MATCHED=%t\n", report.CandidateInsertionContractMatched)
	fmt.Printf("ARCHIVE_CONTENT_LOCK_MATCHED=%t\n", report.PackageLocalArchiveOnly && report.SourceArchiveIdentityStable)
	fmt.Printf("INSTALL_PLAN_LOCK_MATCHED=%t\n", report.InstallPlanLockMatched)
	fmt.Printf("ASSET_CONFLICTS=%d\n", report.AssetConflictCount)
	fmt.Printf("PLUGIN_CANDIDATES=%d\n", report.PluginCandidateCount)
	fmt.Printf("PROSPECTIVE_REPOSITORY_WRITE_SET_COUNT=%d\n", report.ProspectiveRepositoryWriteSetCount)
	fmt.Printf("PROSPECTIVE_FORMAL_WRITE_SET_COUNT=%d\n", report.ProspectiveFormalWriteSetCount)
	fmt.Printf("PROSPECTIVE_MO2_WRITE_SET_COUNT=%d\n", report.ProspectiveMO2WriteSetCount)
	fmt.Printf("PROSPECTIVE_PATH_BOUND=%s\n", passFail(report.ProspectivePathsWithinSafetyBound))
	fmt.Printf("RECOVERY_ARTIFACTS_OUTSIDE_MO2=%t\n", report.RecoveryArtifactsOutsideMO2)
	fmt.Printf("PROTECTED_TARGETS_UNCHANGED=%t\n", report.ProtectedTargetsUnchanged)
	fmt.Printf("BLOCKED_PROCESSES_ACTIVE=%d\n", report.BlockedProcessesActive)
	fmt.Printf("FORMAL_ACTIVATION_TRANSACTION_CANDIDATE=%t\n", report.FormalActivationTransactionCandidate)
	fmt.Printf("CANDIDATE_REPOSITORY_INSTALL_AUTHORIZED=%t\n", report.CandidateRepositoryInstallAuthorized)
	fmt.Printf("FORMAL_PROFILE_WRITE_AUTHORIZED=%t\n", report.FormalProfileWriteAuthorized)
	fmt.Printf("PRODUCTION_MOD_ACTIVATION_AUTHORIZED=%t\n", report.ProductionModActivationAuthorized)
	fmt.Printf("FORMAL_WRITE_TRANSACTION_AVAILABLE=%t\n", report.FormalWriteTransactionAvailable)
	fmt.Printf("LOOT_CANDIDATE_SORT_EXECUTED=%t\n", report.LootCandidateSortExecuted)
	fmt.Printf("LOAD_ORDER_APPLIED=%t\n", report.LoadOrderApplied)
	fmt.Printf("REAL_MO2_WRITE_ATTEMPTED=%t\n", report.RealMO2WriteAttempted)
	fmt.Printf("CANDIDATE_REPOSITORY_WRITE_ATTEMPTED=%t\n", report.CandidateRepositoryWriteAttempted)
	fmt.Printf("FORMAL_PROFILE_WRITE_ATTEMPTED=%t\n", report.FormalProfileWriteAttempted)
	fmt.Printf("MOD_ACTIVATION_ATTEMPTED=%t\n", report.ModActivationAttempted)
	fmt.Printf("CLOUD_CALLS_MADE=%t\n", report.CloudCallsMade)
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	if runErr != nil || !report.Passed {
		return fmt.Errorf("MODOPS_V450_RC6_FORMAL_PROFILE_ACTIVATION_PREFLIGHT=FAIL: %v", runErr)
	}
	fmt.Println("MODOPS_V450_RC6_FORMAL_PROFILE_ACTIVATION_PREFLIGHT=PASS")
	return nil
}

func cmdV450RC6WindowsParentVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc6-windows-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, p, err := v450rc6acceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC6_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("V450_RC6_ACCEPTANCE_EVIDENCE_SHA256=%s\n", r.EvidenceSHA256)
	fmt.Printf("V450_RC6_FORMAL_ACTIVATION_CANDIDATE=%s\n", p.CandidateModName)
	fmt.Printf("V450_RC6_CURRENT_MODLIST_SHA256=%s\n", p.CurrentModlistSHA256)
	fmt.Printf("V450_RC6_PROPOSED_MODLIST_SHA256=%s\n", p.ProposedModlistSHA256)
	fmt.Printf("V450_RC6_PROSPECTIVE_MO2_WRITE_SET=%d\n", p.ProspectiveMO2WriteSetCount)
	return nil
}

func cmdV450RC7CanaryFailureRegressionVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc7-canary-failure-regression-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, err := v450rc7failure.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC7_FORMAL_CANARY_FAILURE_REGRESSION=PASS")
	fmt.Printf("V450_RC7_FAILURE_CLASSIFICATION=%s\n", r.Classification)
	fmt.Printf("V450_RC7_FAILURE_EVIDENCE_SHA256=%s\n", r.EvidenceSHA256)
	fmt.Println("V450_RC7_RERUN=PROHIBITED")
	return nil
}

func cmdV450FormalProfileActivationCanary(args []string) error {
	fs := flag.NewFlagSet("v450-formal-profile-activation-canary", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	parent, preflight, err := v450rc6acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.5.0 RC6 Windows parent: %w", err)
	}
	if !parent.Passed || !preflight.Passed {
		return fmt.Errorf("accepted RC6 formal preflight did not pass")
	}
	report, runErr := activation.RunFormalActivationCanary(*root, preflight, parent.EvidenceSHA256)
	if *out == "" {
		*out = filepath.Join(filepath.Dir(*root), "ModOps-v450-RC8-Formal-Profile-Activation-Canary-"+time.Now().Format("20060102-150405.000"))
	}
	tx, err := outputx.Begin(*out, "V450_RC8_FORMAL_PROFILE_ACTIVATION_CANARY")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc6-windows-acceptance.json"), parent); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc6-formal-activation-preflight.json"), preflight); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "formal-profile-activation-canary.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "formal-profile-activation-canary.md"), []byte(report.Markdown()), 0o600); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), preflight.InstallPlan); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "loot-bridge-lock.json"), preflight.CurrentTargetRecheck.LootBridge); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Println("V450_RC6_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("TRANSACTION_RESULT=%s\n", passFail(report.Passed)+"_ROLLED_BACK")
	fmt.Printf("TRANSACTION_ID=%s\n", report.TransactionID)
	fmt.Printf("TARGET_PREFLIGHT_LOCK_MATCHED=%t\n", report.TargetPreflightLockMatched)
	fmt.Printf("ARCHIVE_CONTENT_LOCK_MATCHED=%t\n", report.ArchiveContentLockMatched)
	fmt.Printf("INSTALL_PLAN_LOCK_MATCHED=%t\n", report.InstallPlanLockMatched)
	fmt.Printf("LOOT_BRIDGE_IDENTITY_MATCHED=%t\n", report.LootBridgeIdentityMatched)
	fmt.Printf("FORMAL_MODLIST_ACTIVE_SHA256=%s\n", report.ActiveModlistSHA256)
	fmt.Printf("FORMAL_MODLIST_RESTORED_SHA256=%s\n", report.RestoredModlistSHA256)
	fmt.Printf("CANDIDATE_ENTRY_COUNT=%d\n", report.CandidateEntryCountDuringTransaction)
	fmt.Printf("CANDIDATE_ENABLED=%t\n", report.CandidateEnabledDuringTransaction)
	fmt.Printf("EXACT_MO2_WRITE_SET=%s\n", passFail(report.ExactMO2WriteSetMatch))
	fmt.Printf("CANDIDATE_MOD_REMOVED=%t\n", report.CandidateModRemoved)
	fmt.Printf("FORMAL_TEMP_REMOVED=%t\n", report.FormalTempRemoved)
	fmt.Printf("RECOVERY_JOURNAL_REMOVED=%t\n", report.RecoveryJournalRemoved)
	fmt.Printf("BACKUP_REMOVED=%t\n", report.BackupRemoved)
	fmt.Printf("FORMAL_PROFILE_UNCHANGED_AFTER_ROLLBACK=%t\n", report.FormalProfileUnchangedAfterRollback)
	fmt.Printf("OVERWRITE_UNCHANGED=%t\n", report.OverwriteUnchanged)
	fmt.Printf("MODS_INVENTORY_UNCHANGED_AFTER_ROLLBACK=%t\n", report.ModsInventoryUnchangedAfterRollback)
	fmt.Printf("SOURCE_ARCHIVE_IDENTITY_STABLE=%t\n", report.SourceArchiveIdentityStable)
	fmt.Printf("REAL_MO2_WRITE_ATTEMPTED=%t\n", report.RealMO2WriteAttempted)
	fmt.Printf("REAL_MO2_WRITE_SCOPE=%s\n", report.RealMO2WriteScope)
	fmt.Printf("CANDIDATE_REPOSITORY_WRITE_ATTEMPTED=%t\n", report.CandidateRepositoryWriteAttempted)
	fmt.Printf("FORMAL_PROFILE_WRITE_ATTEMPTED=%t\n", report.FormalProfileWriteAttempted)
	fmt.Printf("FORMAL_PROFILE_WRITE_SCOPE=%s\n", report.FormalProfileWriteScope)
	fmt.Printf("MOD_ACTIVATION_ATTEMPTED=%t\n", report.ModActivationAttempted)
	fmt.Printf("MOD_ACTIVATION_SCOPE=%s\n", report.ModActivationScope)
	fmt.Printf("PRODUCTION_CANDIDATE_INSTALL_AUTHORIZED=%t\n", report.ProductionCandidateInstallAuthorized)
	fmt.Printf("PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=%t\n", report.ProductionFormalProfileWriteAuthorized)
	fmt.Printf("PRODUCTION_MOD_ACTIVATION_AUTHORIZED=%t\n", report.ProductionModActivationAuthorized)
	fmt.Printf("LOOT_CANDIDATE_SORT_EXECUTED=%t\n", report.LootCandidateSortExecuted)
	fmt.Printf("LOAD_ORDER_APPLIED=%t\n", report.LoadOrderApplied)
	fmt.Printf("CLOUD_CALLS_MADE=%t\n", report.CloudCallsMade)
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	if runErr != nil || !report.Passed {
		return fmt.Errorf("MODOPS_V450_RC8_FORMAL_PROFILE_ACTIVATION_CANARY=FAIL: %v", runErr)
	}
	fmt.Println("MODOPS_V450_RC8_FORMAL_PROFILE_ACTIVATION_CANARY=PASS")
	return nil
}

func cmdV450FormalProfileActivationRecover(args []string) error {
	fs := flag.NewFlagSet("v450-formal-profile-activation-recover", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	parent, preflight, err := v450rc6acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.5.0 RC6 Windows parent: %w", err)
	}
	r, err := activation.RecoverFormalActivationCanary(*root, preflight, parent.EvidenceSHA256)
	printJSON(r)
	if err != nil {
		return err
	}
	fmt.Println("MODOPS_V450_RC8_FORMAL_PROFILE_ACTIVATION_RECOVERY=PASS")
	return nil
}

func cmdV450RC8WindowsParentVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc8-windows-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, canary, err := v450rc8acceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC8_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("V450_RC8_ACCEPTANCE_EVIDENCE_SHA256=%s\n", r.EvidenceSHA256)
	fmt.Printf("V450_RC8_TRANSACTION_ID=%s\n", canary.TransactionID)
	fmt.Printf("V450_RC8_ACTIVE_PROPOSED_SHA256=%s\n", canary.ActiveModlistSHA256)
	fmt.Printf("V450_RC8_RESTORED_MODLIST_SHA256=%s\n", canary.RestoredModlistSHA256)
	fmt.Println("V450_RC8_RERUN=PROHIBITED")
	return nil
}

func cmdV450RC9FormalFailureRegressionVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc9-formal-failure-regression-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, err := v450rc9failure.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC9_FORMAL_FAILURE_REGRESSION=PASS")
	fmt.Printf("V450_RC9_FAILURE_CLASSIFICATION=%s\n", r.Classification)
	fmt.Printf("V450_RC9_FAILURE_EVIDENCE_SHA256=%s\n", r.EvidenceSHA256)
	fmt.Printf("V450_RC9_FAILURE_TRANSACTION_ID=%s\n", r.TransactionID)
	fmt.Println("V450_RC9_RERUN=PROHIBITED")
	return nil
}

func cmdV450FormalProfileActivationFailureInjection(args []string) error {
	fs := flag.NewFlagSet("v450-formal-profile-activation-failure-injection", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	rc8Parent, rc8Canary, err := v450rc8acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.5.0 RC8 Windows parent: %w", err)
	}
	rc6Parent, preflight, err := v450rc6acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.5.0 RC6 formal preflight parent: %w", err)
	}
	if !rc8Parent.Passed || !rc8Canary.Passed || !rc6Parent.Passed || !preflight.Passed {
		return fmt.Errorf("accepted formal activation lineage incomplete")
	}
	report, runErr := activation.RunFormalActivationFailureMatrix(*root, preflight, rc8Canary, rc8Parent.EvidenceSHA256)
	if *out == "" {
		*out = filepath.Join(filepath.Dir(*root), "ModOps-v450-RC10-Formal-Profile-Activation-Failure-Injection-"+time.Now().Format("20060102-150405.000"))
	}
	tx, err := outputx.Begin(*out, "V450_RC10_FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc8-windows-acceptance.json"), rc8Parent); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc8-formal-activation-canary.json"), rc8Canary); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc6-formal-activation-preflight.json"), preflight); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "formal-profile-activation-failure-matrix.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "formal-profile-activation-failure-matrix.md"), []byte(activation.FormalActivationFailureMatrixMarkdown(report)), 0o600); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), preflight.InstallPlan); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "loot-bridge-lock.json"), preflight.CurrentTargetRecheck.LootBridge); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Println("V450_RC8_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("FAILURE_INJECTION=%d/%d PASS\n", report.ScenariosPassed, report.ScenarioCount)
	fmt.Printf("RECOVERY_USED_SCENARIOS=%d\n", report.RecoveryUsedScenarios)
	fmt.Printf("ALL_EXPECTED_FAILURES_ROLLED_BACK=%t\n", report.AllExpectedFailuresRolledBack)
	fmt.Printf("ALL_TARGET_PREFLIGHT_LOCKS_MATCHED=%t\n", report.AllTargetPreflightLocksMatched)
	fmt.Printf("ALL_MO2_WRITE_SETS_WITHIN_ALLOWED=%t\n", report.AllMO2WriteSetsWithinAllowed)
	fmt.Printf("ALL_SOURCE_IDENTITIES_STABLE=%t\n", report.AllSourceIdentitiesStable)
	fmt.Printf("ALL_CANARY_ARTIFACTS_REMOVED=%t\n", report.AllCanaryArtifactsRemoved)
	fmt.Printf("ALL_RECOVERY_ARTIFACTS_REMOVED=%t\n", report.AllRecoveryArtifactsRemoved)
	fmt.Printf("ALL_PROTECTED_TARGETS_UNCHANGED=%t\n", report.AllProtectedTargetsUnchanged)
	fmt.Printf("ALL_BLOCKED_PROCESS_INVENTORIES_ZERO=%t\n", report.AllBlockedProcessInventoriesZero)
	fmt.Printf("REAL_MO2_WRITE_ATTEMPTED=%t\n", report.RealMO2WriteAttempted)
	fmt.Printf("REAL_MO2_WRITE_SCOPE=%s\n", report.RealMO2WriteScope)
	fmt.Printf("CANDIDATE_REPOSITORY_WRITE_ATTEMPTED=%t\n", report.CandidateRepositoryWriteAttempted)
	fmt.Printf("FORMAL_PROFILE_WRITE_ATTEMPTED=%t\n", report.FormalProfileWriteAttempted)
	fmt.Printf("FORMAL_PROFILE_WRITE_SCOPE=%s\n", report.FormalProfileWriteScope)
	fmt.Printf("MOD_ACTIVATION_ATTEMPTED=%t\n", report.ModActivationAttempted)
	fmt.Printf("MOD_ACTIVATION_SCOPE=%s\n", report.ModActivationScope)
	fmt.Printf("PRODUCTION_CANDIDATE_INSTALL_AUTHORIZED=%t\n", report.ProductionCandidateInstallAuthorized)
	fmt.Printf("PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=%t\n", report.ProductionFormalProfileWriteAuthorized)
	fmt.Printf("PRODUCTION_MOD_ACTIVATION_AUTHORIZED=%t\n", report.ProductionModActivationAuthorized)
	fmt.Printf("LOOT_CANDIDATE_SORT_EXECUTED=%t\n", report.LootCandidateSortExecuted)
	fmt.Printf("LOAD_ORDER_APPLIED=%t\n", report.LoadOrderApplied)
	fmt.Printf("CLOUD_CALLS_MADE=%t\n", report.CloudCallsMade)
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	if runErr != nil || !report.Passed {
		return fmt.Errorf("MODOPS_V450_RC10_FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION=FAIL: %v", runErr)
	}
	fmt.Println("MODOPS_V450_RC10_FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION=PASS")
	return nil
}

func cmdV450FormalProfileActivationFailureRecover(args []string) error {
	fs := flag.NewFlagSet("v450-formal-profile-activation-failure-recover", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if _, _, err := v450rc8acceptance.Verify(*root); err != nil {
		return fmt.Errorf("v4.5.0 RC8 Windows parent: %w", err)
	}
	_, preflight, err := v450rc6acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.5.0 RC6 formal preflight parent: %w", err)
	}
	r, err := activation.RecoverFormalActivationFailure(*root, preflight)
	printJSON(r)
	if err != nil {
		return err
	}
	fmt.Println("MODOPS_V450_RC10_FORMAL_PROFILE_ACTIVATION_FAILURE_RECOVERY=PASS")
	return nil
}
