package modarchive

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/filex"
)

type RealMO2FailureScenarioReport struct {
	Scenario                       string    `json:"scenario"`
	GeneratedAt                    time.Time `json:"generated_at"`
	TransactionID                  string    `json:"transaction_id"`
	ExpectedFailure                bool      `json:"expected_failure"`
	InjectedFailure                bool      `json:"injected_failure"`
	InjectedError                  string    `json:"injected_error,omitempty"`
	TransactionResult              string    `json:"transaction_result"`
	TargetPreflightLockMatched     bool      `json:"target_preflight_lock_matched"`
	PackageLocalArchiveOnly        bool      `json:"package_local_archive_only"`
	Archive                        Identity  `json:"archive_identity"`
	InstallPlan                    Plan      `json:"install_plan"`
	CanaryMod                      string    `json:"canary_mod"`
	CanaryProfile                  string    `json:"canary_profile"`
	RecoveryJournalPath            string    `json:"recovery_journal_path"`
	RecoveryUsed                   bool      `json:"recovery_used"`
	AllowedMO2Writes               []string  `json:"allowed_mo2_writes"`
	ObservedMO2Writes              []string  `json:"observed_mo2_writes"`
	MO2WriteSetWithinAllowed       bool      `json:"mo2_write_set_within_allowed"`
	SourceIdentityStable           bool      `json:"source_identity_stable"`
	CanaryValidationPassed         bool      `json:"canary_validation_passed"`
	RollbackSucceeded              bool      `json:"rollback_succeeded"`
	CanaryModRemoved               bool      `json:"canary_mod_removed"`
	CanaryProfileRemoved           bool      `json:"canary_profile_removed"`
	RecoveryJournalRemoved         bool      `json:"recovery_journal_removed"`
	BeforeFormalProfileSHA256      string    `json:"before_formal_profile_sha256"`
	AfterFormalProfileSHA256       string    `json:"after_formal_profile_sha256"`
	BeforeOverwriteSHA256          string    `json:"before_overwrite_sha256"`
	AfterOverwriteSHA256           string    `json:"after_overwrite_sha256"`
	BeforeModsTopLevelSHA256       string    `json:"before_mods_top_level_sha256"`
	AfterModsTopLevelSHA256        string    `json:"after_mods_top_level_sha256"`
	FormalProfileUnchanged         bool      `json:"formal_profile_unchanged"`
	OverwriteUnchanged             bool      `json:"overwrite_unchanged"`
	ModsTopLevelInventoryUnchanged bool      `json:"mods_top_level_inventory_unchanged"`
	BlockedProcessesBefore         []string  `json:"blocked_processes_before"`
	BlockedProcessesAfter          []string  `json:"blocked_processes_after"`
	RealMO2WriteAttempted          bool      `json:"real_mo2_write_attempted"`
	RealMO2WriteScope              string    `json:"real_mo2_write_scope"`
	PermanentModInstallAttempted   bool      `json:"permanent_mod_install_attempted"`
	FormalProfileWriteAttempted    bool      `json:"formal_profile_write_attempted"`
	CloudCallsMade                 bool      `json:"cloud_calls_made"`
	Problems                       []string  `json:"problems,omitempty"`
}

type RealMO2FailureMatrixReport struct {
	SchemaVersion                    string                         `json:"schema_version"`
	Version                          string                         `json:"version"`
	GeneratedAt                      time.Time                      `json:"generated_at"`
	Passed                           bool                           `json:"passed"`
	ScenarioCount                    int                            `json:"scenario_count"`
	ScenariosPassed                  int                            `json:"scenarios_passed"`
	Scenarios                        []RealMO2FailureScenarioReport `json:"scenarios"`
	AllExpectedFailuresRolledBack    bool                           `json:"all_expected_failures_rolled_back"`
	AllTargetPreflightLocksMatched   bool                           `json:"all_target_preflight_locks_matched"`
	AllMO2WriteSetsWithinAllowed     bool                           `json:"all_mo2_write_sets_within_allowed"`
	AllSourceIdentitiesStable        bool                           `json:"all_source_identities_stable"`
	AllCanaryArtifactsRemoved        bool                           `json:"all_canary_artifacts_removed"`
	AllRecoveryJournalsRemoved       bool                           `json:"all_recovery_journals_removed"`
	AllProtectedTargetsUnchanged     bool                           `json:"all_protected_targets_unchanged"`
	AllBlockedProcessInventoriesZero bool                           `json:"all_blocked_process_inventories_zero"`
	RealMO2WriteAttempted            bool                           `json:"real_mo2_write_attempted"`
	RealMO2WriteScope                string                         `json:"real_mo2_write_scope"`
	PermanentModInstallAttempted     bool                           `json:"permanent_mod_install_attempted"`
	FormalProfileWriteAttempted      bool                           `json:"formal_profile_write_attempted"`
	CloudCallsMade                   bool                           `json:"cloud_calls_made"`
	Problems                         []string                       `json:"problems,omitempty"`
}

func RealFailurePoints() []FailurePoint {
	return []FailurePoint{
		FailAfterModDir,
		FailAfterFirstFile,
		FailExtractionHalfway,
		FailAfterExtraction,
		FailAfterModlist,
		FailValidation,
		FailProcessInterrupt,
		FailRollbackInterrupt,
	}
}

func RunRealMO2FailureMatrix(version string, prep Prepared, accepted TargetPreflightReport, recoveryBase string) (RealMO2FailureMatrixReport, error) {
	out := RealMO2FailureMatrixReport{
		SchemaVersion:     "modops.v440-real-mo2-failure-matrix.v1",
		Version:           version,
		GeneratedAt:       time.Now().UTC(),
		RealMO2WriteScope: "DISPOSABLE_CANARY_ONLY",
		Scenarios:         []RealMO2FailureScenarioReport{},
	}
	points := RealFailurePoints()
	for i, point := range points {
		scenarioDir := filepath.Join(recoveryBase, fmt.Sprintf("%02d-%s", i+1, strings.ToLower(string(point))))
		journal := filepath.Join(scenarioDir, accepted.PreviewTransactionID+".json")
		r, err := runRealMO2FailureScenario(prep, accepted, point, journal)
		out.Scenarios = append(out.Scenarios, r)
		if r.RealMO2WriteAttempted {
			out.RealMO2WriteAttempted = true
		}
		if r.PermanentModInstallAttempted {
			out.PermanentModInstallAttempted = true
		}
		if r.FormalProfileWriteAttempted {
			out.FormalProfileWriteAttempted = true
		}
		if r.CloudCallsMade {
			out.CloudCallsMade = true
		}
		if err != nil {
			out.Problems = append(out.Problems, fmt.Sprintf("%s: %v", point, err))
			break
		}
		out.ScenariosPassed++
	}
	out.ScenarioCount = len(out.Scenarios)
	out.AllExpectedFailuresRolledBack = out.ScenarioCount == len(points)
	out.AllTargetPreflightLocksMatched = out.ScenarioCount == len(points)
	out.AllMO2WriteSetsWithinAllowed = out.ScenarioCount == len(points)
	out.AllSourceIdentitiesStable = out.ScenarioCount == len(points)
	out.AllCanaryArtifactsRemoved = out.ScenarioCount == len(points)
	out.AllRecoveryJournalsRemoved = out.ScenarioCount == len(points)
	out.AllProtectedTargetsUnchanged = out.ScenarioCount == len(points)
	out.AllBlockedProcessInventoriesZero = out.ScenarioCount == len(points)

	for _, r := range out.Scenarios {
		out.AllExpectedFailuresRolledBack = out.AllExpectedFailuresRolledBack && r.TransactionResult == "EXPECTED_FAILURE_ROLLED_BACK" && r.InjectedFailure && r.RollbackSucceeded
		out.AllTargetPreflightLocksMatched = out.AllTargetPreflightLocksMatched && r.TargetPreflightLockMatched
		out.AllMO2WriteSetsWithinAllowed = out.AllMO2WriteSetsWithinAllowed && r.MO2WriteSetWithinAllowed
		out.AllSourceIdentitiesStable = out.AllSourceIdentitiesStable && r.SourceIdentityStable
		out.AllCanaryArtifactsRemoved = out.AllCanaryArtifactsRemoved && r.CanaryModRemoved && r.CanaryProfileRemoved
		out.AllRecoveryJournalsRemoved = out.AllRecoveryJournalsRemoved && r.RecoveryJournalRemoved
		out.AllProtectedTargetsUnchanged = out.AllProtectedTargetsUnchanged && r.FormalProfileUnchanged && r.OverwriteUnchanged && r.ModsTopLevelInventoryUnchanged
		out.AllBlockedProcessInventoriesZero = out.AllBlockedProcessInventoriesZero && len(r.BlockedProcessesBefore) == 0 && len(r.BlockedProcessesAfter) == 0
	}
	out.Passed = out.ScenariosPassed == len(points) &&
		out.AllExpectedFailuresRolledBack &&
		out.AllTargetPreflightLocksMatched &&
		out.AllMO2WriteSetsWithinAllowed &&
		out.AllSourceIdentitiesStable &&
		out.AllCanaryArtifactsRemoved &&
		out.AllRecoveryJournalsRemoved &&
		out.AllProtectedTargetsUnchanged &&
		out.AllBlockedProcessInventoriesZero &&
		out.RealMO2WriteAttempted &&
		!out.PermanentModInstallAttempted &&
		!out.FormalProfileWriteAttempted &&
		!out.CloudCallsMade
	if !out.Passed {
		return out, errors.New("real MO2 failure-injection matrix contract failed")
	}
	cleanupRecoveryDir(recoveryBase)
	return out, nil
}

func runRealMO2FailureScenario(prep Prepared, accepted TargetPreflightReport, fp FailurePoint, recoveryJournal string) (RealMO2FailureScenarioReport, error) {
	r := RealMO2FailureScenarioReport{
		Scenario: string(fp), GeneratedAt: time.Now().UTC(), TransactionID: accepted.PreviewTransactionID,
		ExpectedFailure: true, PackageLocalArchiveOnly: true, Archive: prep.IdentityBefore, InstallPlan: prep.Plan,
		CanaryMod: accepted.PlannedCanaryMod, CanaryProfile: accepted.PlannedCanaryProfile,
		RecoveryJournalPath: recoveryJournal, RealMO2WriteScope: "DISPOSABLE_CANARY_ONLY",
		PermanentModInstallAttempted: false, FormalProfileWriteAttempted: false, CloudCallsMade: false,
	}
	if fp == FailNone {
		return r, errors.New("failure scenario cannot use NONE")
	}
	if !accepted.Passed || accepted.PreviewTransactionID == "" || !accepted.PlannedCanaryModAbsent || !accepted.PlannedCanaryProfileAbsent {
		return r, errors.New("accepted RC2 target preflight is incomplete")
	}
	if !samePath(filepath.Join(accepted.MO2Root, "mods", "_ModOpsCanary-"+accepted.PreviewTransactionID), accepted.PlannedCanaryMod) ||
		!samePath(filepath.Join(accepted.MO2Root, "profiles", "_ModOpsCanary-"+accepted.PreviewTransactionID), accepted.PlannedCanaryProfile) {
		return r, errors.New("accepted canary paths are not canonical")
	}
	if !pathAbsent(accepted.PlannedCanaryMod) || !pathAbsent(accepted.PlannedCanaryProfile) {
		return r, errors.New("planned canary path exists before failure scenario")
	}
	if !SameContentIdentity(prep.IdentityBefore, accepted.Archive) || !SameInstallPlan(prep.Plan, accepted.InstallPlan) {
		return r, errors.New("package-local archive content/install plan does not match accepted RC2 target lock")
	}
	processes := collectBlockedProcesses()
	if !processes.Evaluated {
		return r, errors.New("Windows process inventory was not evaluated")
	}
	r.BlockedProcessesBefore = append([]string(nil), processes.ActiveBlocked...)
	if len(processes.ActiveBlocked) != 0 {
		return r, fmt.Errorf("blocked process active before failure scenario: %s", strings.Join(processes.ActiveBlocked, ", "))
	}

	mo2, _, err := filex.RequireDirectory(accepted.MO2Root)
	if err != nil {
		return r, err
	}
	profile, _, err := filex.RequireDirectory(accepted.ProfileRoot)
	if err != nil {
		return r, err
	}
	mods, _, err := filex.RequireDirectory(accepted.ModsRoot)
	if err != nil {
		return r, err
	}
	overwrite, _, err := filex.RequireDirectory(accepted.OverwriteRoot)
	if err != nil {
		return r, err
	}
	if !samePath(filepath.Join(mo2, "mods"), mods) || !samePath(filepath.Join(mo2, "profiles", accepted.ProfileName), profile) || !samePath(filepath.Join(mo2, "overwrite"), overwrite) {
		return r, errors.New("canonical real MO2 target path mismatch")
	}
	exe, err := captureTargetFile(filepath.Join(mo2, "ModOrganizer.exe"))
	if err != nil {
		return r, err
	}
	ini, err := captureTargetFile(filepath.Join(mo2, "ModOrganizer.ini"))
	if err != nil {
		return r, err
	}
	if exe.SizeBytes != accepted.ModOrganizerExe.SizeBytes || !strings.EqualFold(exe.SHA256, accepted.ModOrganizerExe.SHA256) ||
		ini.SizeBytes != accepted.ModOrganizerIni.SizeBytes || !strings.EqualFold(ini.SHA256, accepted.ModOrganizerIni.SHA256) {
		return r, errors.New("MO2 binary/config identity drifted since RC2 preflight")
	}
	beforeProfile, err := SnapshotTree(profile)
	if err != nil {
		return r, err
	}
	beforeOverwrite, err := SnapshotTree(overwrite)
	if err != nil {
		return r, err
	}
	beforeMods, err := snapshotTopLevel(mods)
	if err != nil {
		return r, err
	}
	r.BeforeFormalProfileSHA256 = beforeProfile.Digest
	r.BeforeOverwriteSHA256 = beforeOverwrite.Digest
	r.BeforeModsTopLevelSHA256 = beforeMods.Digest
	if beforeProfile.Digest != accepted.FormalProfileSnapshot.Digest ||
		beforeOverwrite.Digest != accepted.OverwriteSnapshot.Digest ||
		beforeMods.Digest != accepted.ModsTopLevelInventory.Digest {
		return r, errors.New("target drifted since accepted RC2 preflight")
	}
	r.TargetPreflightLockMatched = true

	profileFiles, err := realCanaryProfileFiles(profile)
	if err != nil {
		return r, err
	}
	allowed, err := buildRealAllowed(mo2, accepted.PlannedCanaryMod, accepted.PlannedCanaryProfile, prep.Plan, profileFiles)
	if err != nil {
		return r, err
	}
	rec := newRecorder(mo2, allowed)
	r.AllowedMO2Writes = append([]string(nil), allowed...)

	if recoveryJournal == "" {
		return r, errors.New("recovery journal path is required")
	}
	if err := writeRealRecoveryJournal(recoveryJournal, accepted); err != nil {
		return r, err
	}
	r.RealMO2WriteAttempted = true

	injected := func(point FailurePoint) error {
		if fp == point {
			r.InjectedFailure = true
			err := fmt.Errorf("injected failure: %s", point)
			r.InjectedError = err.Error()
			return err
		}
		return nil
	}
	owner := func(kind string) []byte {
		b, _ := json.Marshal(map[string]any{"schema_version": "modops.owner.v1", "transaction_id": accepted.PreviewTransactionID, "artifact_kind": kind})
		return append(b, '\n')
	}

	runErr := func() error {
		if err := rec.mkdir(accepted.PlannedCanaryMod); err != nil {
			return err
		}
		if err := rec.create(filepath.Join(accepted.PlannedCanaryMod, ".modops-owner.json"), owner("CANARY_MOD")); err != nil {
			return err
		}
		if err := injected(FailAfterModDir); err != nil {
			return err
		}
		halfway := (len(prep.Plan.Entries) + 1) / 2
		for i, e := range prep.Plan.Entries {
			src := filepath.Join(prep.StagingRoot, filepath.FromSlash(e.ArchivePath))
			dst := filepath.Join(accepted.PlannedCanaryMod, filepath.FromSlash(e.TargetPath))
			data, err := readBounded(src, e.SizeBytes)
			if err != nil {
				return err
			}
			if err := rec.create(dst, data); err != nil {
				return err
			}
			if i == 0 {
				if err := injected(FailAfterFirstFile); err != nil {
					return err
				}
			}
			if i+1 == halfway {
				if err := injected(FailExtractionHalfway); err != nil {
					return err
				}
			}
		}
		if err := injected(FailAfterExtraction); err != nil {
			return err
		}
		if err := rec.mkdir(accepted.PlannedCanaryProfile); err != nil {
			return err
		}
		if err := rec.create(filepath.Join(accepted.PlannedCanaryProfile, ".modops-owner.json"), owner("CANARY_PROFILE")); err != nil {
			return err
		}
		for _, rel := range profileFiles {
			data, err := os.ReadFile(filepath.Join(profile, filepath.FromSlash(rel)))
			if err != nil {
				return err
			}
			if err := rec.create(filepath.Join(accepted.PlannedCanaryProfile, filepath.FromSlash(rel)), data); err != nil {
				return err
			}
		}
		modlist := filepath.Join(accepted.PlannedCanaryProfile, "modlist.txt")
		data, err := os.ReadFile(modlist)
		if err != nil {
			return err
		}
		data = append([]byte("+_ModOpsCanary-"+accepted.PreviewTransactionID+"\r\n"), data...)
		if err := rec.overwrite(modlist, data); err != nil {
			return err
		}
		if err := injected(FailAfterModlist); err != nil {
			return err
		}
		if fp == FailValidation {
			r.InjectedFailure = true
			err := errors.New("injected validation failure")
			r.InjectedError = err.Error()
			return err
		}
		if err := validateCanary(prep, accepted.PlannedCanaryMod, accepted.PlannedCanaryProfile, accepted.PreviewTransactionID); err != nil {
			return err
		}
		r.CanaryValidationPassed = true
		if fp == FailProcessInterrupt {
			r.InjectedFailure = true
			r.RecoveryUsed = true
			err := errors.New("simulated process interruption")
			r.InjectedError = err.Error()
			return err
		}
		mid := collectBlockedProcesses()
		if !mid.Evaluated || len(mid.ActiveBlocked) != 0 {
			return fmt.Errorf("blocked process became active during failure scenario: %v", mid.ActiveBlocked)
		}
		return nil
	}()

	r.ObservedMO2Writes = sortedKeys(rec.observed)
	r.MO2WriteSetWithinAllowed = rec.withinAllowed()

	rollbackErr := error(nil)
	switch fp {
	case FailProcessInterrupt:
		r.RecoveryUsed = true
		rollbackErr = recoverRealOwned(accepted, recoveryJournal)
	case FailRollbackInterrupt:
		r.InjectedFailure = true
		r.InjectedError = "injected rollback interruption after canary profile removal"
		if err := removeOwned(accepted.PlannedCanaryProfile, accepted.PreviewTransactionID, "CANARY_PROFILE"); err != nil {
			rollbackErr = err
		} else {
			r.RecoveryUsed = true
			rollbackErr = recoverRealOwned(accepted, recoveryJournal)
		}
	default:
		if err := rollbackRealOwned(accepted.PreviewTransactionID, accepted.PlannedCanaryMod, accepted.PlannedCanaryProfile); err != nil {
			rollbackErr = err
		} else {
			rollbackErr = removeRecoveryJournal(recoveryJournal)
		}
	}
	if rollbackErr == nil {
		r.RollbackSucceeded = true
	} else {
		r.Problems = append(r.Problems, "rollback/recovery: "+rollbackErr.Error())
	}
	if runErr == nil && fp != FailRollbackInterrupt {
		r.Problems = append(r.Problems, "expected failure was not injected")
	}
	if runErr != nil && !r.InjectedFailure {
		r.Problems = append(r.Problems, "unexpected transaction error: "+runErr.Error())
	}

	_, modErr := os.Lstat(accepted.PlannedCanaryMod)
	r.CanaryModRemoved = os.IsNotExist(modErr)
	_, profileErr := os.Lstat(accepted.PlannedCanaryProfile)
	r.CanaryProfileRemoved = os.IsNotExist(profileErr)
	_, journalErr := os.Lstat(recoveryJournal)
	r.RecoveryJournalRemoved = os.IsNotExist(journalErr)

	afterProfile, apErr := SnapshotTree(profile)
	afterOverwrite, aoErr := SnapshotTree(overwrite)
	afterMods, amErr := snapshotTopLevel(mods)
	if apErr == nil {
		r.AfterFormalProfileSHA256 = afterProfile.Digest
	} else {
		r.Problems = append(r.Problems, "after formal profile snapshot: "+apErr.Error())
	}
	if aoErr == nil {
		r.AfterOverwriteSHA256 = afterOverwrite.Digest
	} else {
		r.Problems = append(r.Problems, "after overwrite snapshot: "+aoErr.Error())
	}
	if amErr == nil {
		r.AfterModsTopLevelSHA256 = afterMods.Digest
	} else {
		r.Problems = append(r.Problems, "after mods inventory: "+amErr.Error())
	}
	r.FormalProfileUnchanged = apErr == nil && afterProfile.Digest == beforeProfile.Digest && afterProfile.Digest == accepted.FormalProfileSnapshot.Digest
	r.OverwriteUnchanged = aoErr == nil && afterOverwrite.Digest == beforeOverwrite.Digest && afterOverwrite.Digest == accepted.OverwriteSnapshot.Digest
	r.ModsTopLevelInventoryUnchanged = amErr == nil && afterMods.Digest == beforeMods.Digest && afterMods.Digest == accepted.ModsTopLevelInventory.Digest

	current, idErr := CaptureIdentity(prep.IdentityBefore.Path)
	r.SourceIdentityStable = idErr == nil && sameIdentity(prep.IdentityBefore, current)
	endProcesses := collectBlockedProcesses()
	if endProcesses.Evaluated {
		r.BlockedProcessesAfter = append([]string(nil), endProcesses.ActiveBlocked...)
	} else {
		r.Problems = append(r.Problems, "final process inventory unavailable")
	}

	contract := r.TargetPreflightLockMatched &&
		r.InjectedFailure &&
		r.RollbackSucceeded &&
		r.CanaryModRemoved &&
		r.CanaryProfileRemoved &&
		r.RecoveryJournalRemoved &&
		r.MO2WriteSetWithinAllowed &&
		r.SourceIdentityStable &&
		r.FormalProfileUnchanged &&
		r.OverwriteUnchanged &&
		r.ModsTopLevelInventoryUnchanged &&
		endProcesses.Evaluated &&
		len(endProcesses.ActiveBlocked) == 0 &&
		r.RealMO2WriteAttempted &&
		!r.PermanentModInstallAttempted &&
		!r.FormalProfileWriteAttempted &&
		!r.CloudCallsMade
	if contract && (runErr != nil || fp == FailRollbackInterrupt) {
		r.TransactionResult = "EXPECTED_FAILURE_ROLLED_BACK"
		return r, nil
	}
	r.TransactionResult = "FAIL_CONTRACT"
	return r, errors.New("real MO2 failure scenario contract failed")
}

func removeRecoveryJournal(path string) error {
	if err := os.Remove(path); err != nil && !os.IsNotExist(err) {
		return err
	}
	cleanupRecoveryDir(filepath.Dir(path))
	return nil
}

func recoverRealOwned(accepted TargetPreflightReport, journal string) error {
	if err := rollbackRealOwned(accepted.PreviewTransactionID, accepted.PlannedCanaryMod, accepted.PlannedCanaryProfile); err != nil {
		return err
	}
	return removeRecoveryJournal(journal)
}

func RealMO2FailureMatrixMarkdown(r RealMO2FailureMatrixReport) string {
	var b strings.Builder
	b.WriteString("# v4.4.0 RC5 Real MO2 Failure-Injection / Recovery Qualification\n\n")
	fmt.Fprintf(&b, "- Passed: `%t`\n- Scenarios: `%d/%d`\n", r.Passed, r.ScenariosPassed, len(RealFailurePoints()))
	fmt.Fprintf(&b, "- All expected failures rolled back: `%t`\n", r.AllExpectedFailuresRolledBack)
	fmt.Fprintf(&b, "- All MO2 writes within allowlist: `%t`\n", r.AllMO2WriteSetsWithinAllowed)
	fmt.Fprintf(&b, "- All protected targets unchanged: `%t`\n", r.AllProtectedTargetsUnchanged)
	fmt.Fprintf(&b, "- All recovery journals removed: `%t`\n", r.AllRecoveryJournalsRemoved)
	fmt.Fprintf(&b, "- Real MO2 write scope: `%s`\n", r.RealMO2WriteScope)
	fmt.Fprintf(&b, "- Permanent install attempted: `%t`\n- Formal Profile write attempted: `%t`\n- Cloud calls: `%t`\n", r.PermanentModInstallAttempted, r.FormalProfileWriteAttempted, r.CloudCallsMade)
	for _, s := range r.Scenarios {
		fmt.Fprintf(&b, "\n## %s\n- Result: `%s`\n- Recovery used: `%t`\n- Rollback: `%t`\n- Target unchanged: `%t`\n",
			s.Scenario, s.TransactionResult, s.RecoveryUsed, s.RollbackSucceeded,
			s.FormalProfileUnchanged && s.OverwriteUnchanged && s.ModsTopLevelInventoryUnchanged)
	}
	return b.String()
}
