package activation

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modarchive"
)

type FormalActivationFailurePoint string

const (
	FailFormalAfterCandidateDir   FormalActivationFailurePoint = "AFTER_CANDIDATE_MOD_DIRECTORY_CREATION"
	FailFormalAfterFirstFile      FormalActivationFailurePoint = "AFTER_FIRST_CANDIDATE_FILE"
	FailFormalAfterExtraction     FormalActivationFailurePoint = "AFTER_CANDIDATE_MOD_EXTRACTION"
	FailFormalAfterTempPrepare    FormalActivationFailurePoint = "AFTER_FORMAL_TEMP_PREPARE"
	FailFormalAfterModlistReplace FormalActivationFailurePoint = "AFTER_FORMAL_MODLIST_REPLACE"
	FailFormalValidation          FormalActivationFailurePoint = "VALIDATION_FAILURE_AFTER_FORMAL_ACTIVATION"
	FailFormalProcessInterrupt    FormalActivationFailurePoint = "SIMULATED_PROCESS_INTERRUPTION"
	FailFormalRollbackInterrupt   FormalActivationFailurePoint = "ROLLBACK_INTERRUPTION"
)

func FormalActivationFailurePoints() []FormalActivationFailurePoint {
	return []FormalActivationFailurePoint{FailFormalAfterCandidateDir, FailFormalAfterFirstFile, FailFormalAfterExtraction, FailFormalAfterTempPrepare, FailFormalAfterModlistReplace, FailFormalValidation, FailFormalProcessInterrupt, FailFormalRollbackInterrupt}
}

type FormalActivationFailurePolicy struct {
	SchemaVersion          string `json:"schema_version"`
	Phase                  string `json:"phase"`
	CandidateOwnerMarker   string `json:"candidate_owner_marker"`
	FormalTempPrefix       string `json:"formal_temp_prefix"`
	RecoveryDirectoryName  string `json:"recovery_directory_name"`
	CanonicalModlistHeader string `json:"canonical_modlist_header"`
	MaxWindowsPath         int    `json:"max_windows_path"`
	PackageLocalFixture    struct {
		Filename     string `json:"filename"`
		RelativePath string `json:"relative_path"`
		SizeBytes    int64  `json:"size_bytes"`
		SHA256       string `json:"sha256"`
	} `json:"package_local_fixture"`
	FailurePoints                                  []FormalActivationFailurePoint `json:"failure_points"`
	RecoveryRequiredPoints                         []FormalActivationFailurePoint `json:"recovery_required_points"`
	MandatoryRollback                              bool                           `json:"mandatory_rollback"`
	FormalFailureInjectionAuthorized               bool                           `json:"formal_failure_injection_authorized"`
	FormalRecoveryQualificationAuthorized          bool                           `json:"formal_recovery_qualification_authorized"`
	CandidateRepositoryCanaryInstallAuthorized     bool                           `json:"candidate_repository_canary_install_authorized"`
	FormalCanaryProfileWriteAuthorized             bool                           `json:"formal_canary_profile_write_authorized"`
	ProductionCandidateRepositoryInstallAuthorized bool                           `json:"production_candidate_repository_install_authorized"`
	ProductionFormalProfileWriteAuthorized         bool                           `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized              bool                           `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized                    bool                           `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized                       bool                           `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                           bool                           `json:"cloud_calls_authorized"`
}

type FormalActivationFailureScenarioReport struct {
	Scenario                               FormalActivationFailurePoint `json:"scenario"`
	GeneratedAt                            time.Time                    `json:"generated_at"`
	TransactionID                          string                       `json:"transaction_id"`
	ExpectedFailure                        bool                         `json:"expected_failure"`
	InjectedFailure                        bool                         `json:"injected_failure"`
	RecoveryUsed                           bool                         `json:"recovery_used"`
	RollbackSucceeded                      bool                         `json:"rollback_succeeded"`
	TransactionResult                      string                       `json:"transaction_result"`
	RC8AcceptanceParentLocked              bool                         `json:"rc8_acceptance_parent_locked"`
	TargetPreflightLockMatched             bool                         `json:"target_preflight_lock_matched"`
	ArchiveContentLockMatched              bool                         `json:"archive_content_lock_matched"`
	InstallPlanLockMatched                 bool                         `json:"install_plan_lock_matched"`
	LootBridgeIdentityMatched              bool                         `json:"loot_bridge_identity_matched"`
	SourceArchiveIdentityStable            bool                         `json:"source_archive_identity_stable"`
	CandidatePayloadValidated              bool                         `json:"candidate_payload_validated"`
	ActiveProposedModlistObserved          bool                         `json:"active_proposed_modlist_observed"`
	CandidateEnabledObserved               bool                         `json:"candidate_enabled_observed"`
	AllowedMO2Writes                       []string                     `json:"allowed_mo2_writes"`
	ObservedMO2Writes                      []string                     `json:"observed_mo2_writes"`
	MO2WriteSetWithinAllowed               bool                         `json:"mo2_write_set_within_allowed"`
	BeforeFormalProfileSHA256              string                       `json:"before_formal_profile_sha256"`
	AfterFormalProfileSHA256               string                       `json:"after_formal_profile_sha256"`
	BeforeOverwriteSHA256                  string                       `json:"before_overwrite_sha256"`
	AfterOverwriteSHA256                   string                       `json:"after_overwrite_sha256"`
	BeforeModsInventorySHA256              string                       `json:"before_mods_inventory_sha256"`
	AfterModsInventorySHA256               string                       `json:"after_mods_inventory_sha256"`
	FormalProfileUnchanged                 bool                         `json:"formal_profile_unchanged"`
	OverwriteUnchanged                     bool                         `json:"overwrite_unchanged"`
	ModsInventoryUnchanged                 bool                         `json:"mods_inventory_unchanged"`
	CandidateModRemoved                    bool                         `json:"candidate_mod_removed"`
	FormalTempRemoved                      bool                         `json:"formal_temp_removed"`
	RecoveryJournalRemoved                 bool                         `json:"recovery_journal_removed"`
	BackupRemoved                          bool                         `json:"backup_removed"`
	BlockedProcessesBefore                 []string                     `json:"blocked_processes_before"`
	BlockedProcessesAfter                  []string                     `json:"blocked_processes_after"`
	RealMO2WriteAttempted                  bool                         `json:"real_mo2_write_attempted"`
	CandidateRepositoryWriteAttempted      bool                         `json:"candidate_repository_write_attempted"`
	FormalProfileWriteAttempted            bool                         `json:"formal_profile_write_attempted"`
	ModActivationAttempted                 bool                         `json:"mod_activation_attempted"`
	ProductionCandidateInstallAuthorized   bool                         `json:"production_candidate_install_authorized"`
	ProductionFormalProfileWriteAuthorized bool                         `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool                         `json:"production_mod_activation_authorized"`
	LootCandidateSortExecuted              bool                         `json:"loot_candidate_sort_executed"`
	LoadOrderApplied                       bool                         `json:"load_order_applied"`
	CloudCallsMade                         bool                         `json:"cloud_calls_made"`
}

type FormalActivationFailureMatrixReport struct {
	SchemaVersion                          string                                  `json:"schema_version"`
	Version                                string                                  `json:"version"`
	GeneratedAt                            time.Time                               `json:"generated_at"`
	Passed                                 bool                                    `json:"passed"`
	Phase                                  string                                  `json:"phase"`
	ScenarioCount                          int                                     `json:"scenario_count"`
	ScenariosPassed                        int                                     `json:"scenarios_passed"`
	RecoveryUsedScenarios                  int                                     `json:"recovery_used_scenarios"`
	Scenarios                              []FormalActivationFailureScenarioReport `json:"scenarios"`
	AllExpectedFailuresRolledBack          bool                                    `json:"all_expected_failures_rolled_back"`
	AllTargetPreflightLocksMatched         bool                                    `json:"all_target_preflight_locks_matched"`
	AllRC8AcceptanceParentLocksMatched     bool                                    `json:"all_rc8_acceptance_parent_locks_matched"`
	AllArchiveLocksMatched                 bool                                    `json:"all_archive_locks_matched"`
	AllInstallPlanLocksMatched             bool                                    `json:"all_install_plan_locks_matched"`
	AllLootBridgeLocksMatched              bool                                    `json:"all_loot_bridge_locks_matched"`
	AllMO2WriteSetsWithinAllowed           bool                                    `json:"all_mo2_write_sets_within_allowed"`
	AllSourceIdentitiesStable              bool                                    `json:"all_source_identities_stable"`
	AllCanaryArtifactsRemoved              bool                                    `json:"all_canary_artifacts_removed"`
	AllRecoveryArtifactsRemoved            bool                                    `json:"all_recovery_artifacts_removed"`
	RecoveryMatrixRootRemoved              bool                                    `json:"recovery_matrix_root_removed"`
	AllProtectedTargetsUnchanged           bool                                    `json:"all_protected_targets_unchanged"`
	AllBlockedProcessInventoriesZero       bool                                    `json:"all_blocked_process_inventories_zero"`
	RealMO2WriteAttempted                  bool                                    `json:"real_mo2_write_attempted"`
	RealMO2WriteScope                      string                                  `json:"real_mo2_write_scope"`
	CandidateRepositoryWriteAttempted      bool                                    `json:"candidate_repository_write_attempted"`
	FormalProfileWriteAttempted            bool                                    `json:"formal_profile_write_attempted"`
	FormalProfileWriteScope                string                                  `json:"formal_profile_write_scope"`
	ModActivationAttempted                 bool                                    `json:"mod_activation_attempted"`
	ModActivationScope                     string                                  `json:"mod_activation_scope"`
	ProductionCandidateInstallAuthorized   bool                                    `json:"production_candidate_install_authorized"`
	ProductionFormalProfileWriteAuthorized bool                                    `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool                                    `json:"production_mod_activation_authorized"`
	LootCandidateSortExecuted              bool                                    `json:"loot_candidate_sort_executed"`
	LoadOrderApplied                       bool                                    `json:"load_order_applied"`
	CloudCallsMade                         bool                                    `json:"cloud_calls_made"`
	Problems                               []string                                `json:"problems,omitempty"`
}

func loadFormalActivationFailurePolicy(root string) (FormalActivationFailurePolicy, error) {
	var p FormalActivationFailurePolicy
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-formal-activation-failure-injection-policy.json"), 1<<20, &p, true); err != nil {
		return p, err
	}
	if p.SchemaVersion != "modops.v450-formal-activation-failure-injection-policy.v1" || p.Phase != "FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION_RECOVERY_QUALIFICATION" || !p.MandatoryRollback || !p.FormalFailureInjectionAuthorized || !p.FormalRecoveryQualificationAuthorized || !p.CandidateRepositoryCanaryInstallAuthorized || !p.FormalCanaryProfileWriteAuthorized || p.ProductionCandidateRepositoryInstallAuthorized || p.ProductionFormalProfileWriteAuthorized || p.ProductionModActivationAuthorized || p.LootCandidateSortAuthorized || p.LoadOrderApplyAuthorized || p.CloudCallsAuthorized {
		return p, errors.New("formal failure-injection policy boundary mismatch")
	}
	pts := FormalActivationFailurePoints()
	if len(p.FailurePoints) != len(pts) {
		return p, errors.New("formal failure point count mismatch")
	}
	for i := range pts {
		if p.FailurePoints[i] != pts[i] {
			return p, fmt.Errorf("formal failure point order mismatch at %d", i)
		}
	}
	if len(p.RecoveryRequiredPoints) != 2 || p.RecoveryRequiredPoints[0] != FailFormalProcessInterrupt || p.RecoveryRequiredPoints[1] != FailFormalRollbackInterrupt {
		return p, errors.New("formal recovery points mismatch")
	}
	if p.PackageLocalFixture.Filename != "synthetic-harmless-mod.zip" || filepath.ToSlash(p.PackageLocalFixture.RelativePath) != "fixtures/v440/synthetic-harmless-mod.zip" || p.PackageLocalFixture.SizeBytes != 852 || !strings.EqualFold(p.PackageLocalFixture.SHA256, "C5B958481464A367086F3C958657D50517F9DC1F0A9464BA3D5F079BC7DB51AF") {
		return p, errors.New("formal failure fixture lock mismatch")
	}
	return p, nil
}

func RunFormalActivationFailureMatrix(root string, accepted FormalActivationPreflightReport, acceptedRC8 FormalActivationCanaryReport, rc8EvidenceSHA string) (FormalActivationFailureMatrixReport, error) {
	p, err := loadFormalActivationFailurePolicy(root)
	if err != nil {
		return FormalActivationFailureMatrixReport{}, err
	}
	if _, err := loadFormalCanarySerializationLock(root); err != nil {
		return FormalActivationFailureMatrixReport{}, err
	}
	if err := validateAcceptedFormalPreflight(accepted); err != nil {
		return FormalActivationFailureMatrixReport{}, err
	}
	if !acceptedRC8.Passed || acceptedRC8.Version != "0.2.0-preview.4.5.0.rc.8" || !strings.EqualFold(acceptedRC8.CurrentModlistSHA256, accepted.CurrentModlistSHA256) || !strings.EqualFold(acceptedRC8.ProposedModlistSHA256, accepted.ProposedModlistSHA256) || !strings.EqualFold(acceptedRC8.RestoredModlistSHA256, accepted.CurrentModlistSHA256) || !acceptedRC8.FormalProfileUnchangedAfterRollback || !acceptedRC8.OverwriteUnchanged || !acceptedRC8.ModsInventoryUnchangedAfterRollback {
		return FormalActivationFailureMatrixReport{}, errors.New("accepted RC8 formal canary is not a clean parent")
	}
	out := FormalActivationFailureMatrixReport{SchemaVersion: "modops.v450-formal-activation-failure-matrix.v1", Version: buildinfo.Version, GeneratedAt: time.Now().UTC(), Phase: p.Phase, RealMO2WriteScope: "FORMAL_ACTIVATION_CANARY_CANDIDATE_REPOSITORY_AND_EXACT_MODLIST_ONLY", FormalProfileWriteScope: "FORMAL_PROFILE_MODLIST_ONLY_MANDATORY_ROLLBACK", ModActivationScope: "FORMAL_PROFILE_CANARY_ONLY_MANDATORY_ROLLBACK", Scenarios: []FormalActivationFailureScenarioReport{}}
	for i, pt := range FormalActivationFailurePoints() {
		r, runErr := runFormalFailureScenario(root, p, accepted, rc8EvidenceSHA, i, pt)
		out.Scenarios = append(out.Scenarios, r)
		if r.RecoveryUsed {
			out.RecoveryUsedScenarios++
		}
		if r.RealMO2WriteAttempted {
			out.RealMO2WriteAttempted = true
		}
		if r.CandidateRepositoryWriteAttempted {
			out.CandidateRepositoryWriteAttempted = true
		}
		if r.FormalProfileWriteAttempted {
			out.FormalProfileWriteAttempted = true
		}
		if r.ModActivationAttempted {
			out.ModActivationAttempted = true
		}
		if runErr != nil {
			out.Problems = append(out.Problems, fmt.Sprintf("%s: %v", pt, runErr))
			break
		}
		out.ScenariosPassed++
	}
	out.ScenarioCount = len(out.Scenarios)
	full := out.ScenarioCount == len(FormalActivationFailurePoints())
	out.AllExpectedFailuresRolledBack = full
	out.AllTargetPreflightLocksMatched = full
	out.AllRC8AcceptanceParentLocksMatched = full
	out.AllArchiveLocksMatched = full
	out.AllInstallPlanLocksMatched = full
	out.AllLootBridgeLocksMatched = full
	out.AllMO2WriteSetsWithinAllowed = full
	out.AllSourceIdentitiesStable = full
	out.AllCanaryArtifactsRemoved = full
	out.AllRecoveryArtifactsRemoved = full
	out.AllProtectedTargetsUnchanged = full
	out.AllBlockedProcessInventoriesZero = full
	for _, r := range out.Scenarios {
		out.AllExpectedFailuresRolledBack = out.AllExpectedFailuresRolledBack && r.ExpectedFailure && r.InjectedFailure && r.RollbackSucceeded && r.TransactionResult == "EXPECTED_FAILURE_ROLLED_BACK"
		out.AllTargetPreflightLocksMatched = out.AllTargetPreflightLocksMatched && r.TargetPreflightLockMatched
		out.AllRC8AcceptanceParentLocksMatched = out.AllRC8AcceptanceParentLocksMatched && r.RC8AcceptanceParentLocked
		out.AllArchiveLocksMatched = out.AllArchiveLocksMatched && r.ArchiveContentLockMatched
		out.AllInstallPlanLocksMatched = out.AllInstallPlanLocksMatched && r.InstallPlanLockMatched
		out.AllLootBridgeLocksMatched = out.AllLootBridgeLocksMatched && r.LootBridgeIdentityMatched
		out.AllMO2WriteSetsWithinAllowed = out.AllMO2WriteSetsWithinAllowed && r.MO2WriteSetWithinAllowed
		out.AllSourceIdentitiesStable = out.AllSourceIdentitiesStable && r.SourceArchiveIdentityStable
		out.AllCanaryArtifactsRemoved = out.AllCanaryArtifactsRemoved && r.CandidateModRemoved && r.FormalTempRemoved
		out.AllRecoveryArtifactsRemoved = out.AllRecoveryArtifactsRemoved && r.RecoveryJournalRemoved && r.BackupRemoved
		out.AllProtectedTargetsUnchanged = out.AllProtectedTargetsUnchanged && r.FormalProfileUnchanged && r.OverwriteUnchanged && r.ModsInventoryUnchanged
		out.AllBlockedProcessInventoriesZero = out.AllBlockedProcessInventoriesZero && len(r.BlockedProcessesBefore) == 0 && len(r.BlockedProcessesAfter) == 0
	}
	matrixRecoveryRoot := filepath.Join(filepath.Dir(root), p.RecoveryDirectoryName)
	_ = os.Remove(matrixRecoveryRoot)
	out.RecoveryMatrixRootRemoved = absent(matrixRecoveryRoot)
	out.Passed = out.ScenariosPassed == len(FormalActivationFailurePoints()) && out.RecoveryUsedScenarios == 2 && out.AllExpectedFailuresRolledBack && out.AllTargetPreflightLocksMatched && out.AllRC8AcceptanceParentLocksMatched && out.AllArchiveLocksMatched && out.AllInstallPlanLocksMatched && out.AllLootBridgeLocksMatched && out.AllMO2WriteSetsWithinAllowed && out.AllSourceIdentitiesStable && out.AllCanaryArtifactsRemoved && out.AllRecoveryArtifactsRemoved && out.RecoveryMatrixRootRemoved && out.AllProtectedTargetsUnchanged && out.AllBlockedProcessInventoriesZero && out.RealMO2WriteAttempted && out.CandidateRepositoryWriteAttempted && out.FormalProfileWriteAttempted && out.ModActivationAttempted && !out.ProductionCandidateInstallAuthorized && !out.ProductionFormalProfileWriteAuthorized && !out.ProductionModActivationAuthorized && !out.LootCandidateSortExecuted && !out.LoadOrderApplied && !out.CloudCallsMade
	if !out.Passed {
		return out, errors.New("formal activation failure matrix did not satisfy all gates")
	}
	return out, nil
}

func runFormalFailureScenario(root string, p FormalActivationFailurePolicy, accepted FormalActivationPreflightReport, rc8EvidenceSHA string, index int, pt FormalActivationFailurePoint) (r FormalActivationFailureScenarioReport, runErr error) {
	txid := strings.ToLower(hashx.String(strings.ToUpper(rc8EvidenceSHA) + "|" + fmt.Sprintf("%02d", index) + "|" + string(pt))[:12])
	recoveryRoot := filepath.Join(filepath.Dir(root), p.RecoveryDirectoryName, fmt.Sprintf("%02d-%s", index+1, strings.ToLower(string(pt))))
	journalPath := filepath.Join(recoveryRoot, txid+".json")
	backupPath := filepath.Join(recoveryRoot, txid+"-modlist.before.bin")
	formalTemp := accepted.PlannedFormalTempPath
	formalModlist := filepath.Join(accepted.ProfileRoot, "modlist.txt")
	r = FormalActivationFailureScenarioReport{Scenario: pt, GeneratedAt: time.Now().UTC(), TransactionID: txid, ExpectedFailure: true, RC8AcceptanceParentLocked: true, ProductionCandidateInstallAuthorized: false, ProductionFormalProfileWriteAuthorized: false, ProductionModActivationAuthorized: false, LootCandidateSortExecuted: false, LoadOrderApplied: false, CloudCallsMade: false}
	if pathWithin(accepted.MO2Root, recoveryRoot) || !pathWithin(accepted.ModsRoot, accepted.CandidateModPath) || !pathWithin(accepted.ProfileRoot, formalTemp) {
		return r, errors.New("formal failure path binding violation")
	}
	for _, x := range []string{accepted.CandidateModPath, formalTemp, journalPath, backupPath} {
		if len(x) > p.MaxWindowsPath {
			return r, fmt.Errorf("formal failure path exceeds bound: %s", x)
		}
	}
	stage, err := os.MkdirTemp("", "modops-v450-rc10-formal-failure-*")
	if err != nil {
		return r, err
	}
	defer os.RemoveAll(stage)
	fixture := filepath.Join(root, filepath.FromSlash(p.PackageLocalFixture.RelativePath))
	fi, err := os.Stat(fixture)
	if err != nil {
		return r, err
	}
	if !fi.Mode().IsRegular() || fi.Size() != p.PackageLocalFixture.SizeBytes {
		return r, errors.New("formal failure fixture size/type mismatch")
	}
	fh, err := hashx.FileStable(fixture, 3)
	if err != nil || !strings.EqualFold(fh.SHA256, p.PackageLocalFixture.SHA256) {
		return r, errors.New("formal failure fixture hash mismatch")
	}
	prep, err := modarchive.Prepare(fixture, filepath.Join(stage, "archive"))
	if err != nil {
		return r, err
	}
	r.ArchiveContentLockMatched = modarchive.SameContentIdentity(prep.IdentityAfter, accepted.ArchiveIdentity)
	r.InstallPlanLockMatched = modarchive.SameInstallPlan(prep.Plan, accepted.InstallPlan)
	r.SourceArchiveIdentityStable = prep.IdentityBefore.Stable && prep.IdentityAfter.Stable && sameConcreteIdentity(prep.IdentityBefore, prep.IdentityAfter)
	if !r.ArchiveContentLockMatched || !r.InstallPlanLockMatched || !r.SourceArchiveIdentityStable {
		return r, errors.New("formal failure archive/install plan drift")
	}
	current, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: accepted.GameRoot, MO2Root: accepted.MO2Root, ProfileName: accepted.ProfileName, ProfileRoot: accepted.ProfileRoot, ModsRoot: accepted.ModsRoot, OverwriteRoot: accepted.OverwriteRoot, Archive: prep})
	if err != nil {
		return r, err
	}
	r.BlockedProcessesBefore = append([]string(nil), current.ProcessInventory.ActiveBlocked...)
	if len(r.BlockedProcessesBefore) != 0 || !sameTargetForFormalCanary(current, accepted) {
		return r, errors.New("formal failure target drift or blocked process")
	}
	r.TargetPreflightLockMatched = true
	r.BeforeFormalProfileSHA256 = current.FormalProfileSnapshot.Digest
	r.BeforeOverwriteSHA256 = current.OverwriteSnapshot.Digest
	r.BeforeModsInventorySHA256 = current.ModsTopLevelInventory.Digest
	activePolicy, err := LoadPolicy(root)
	if err != nil {
		return r, err
	}
	loot, err := verifyLootBridge(accepted.MO2Root, activePolicy)
	if err != nil {
		return r, err
	}
	r.LootBridgeIdentityMatched = loot.Passed && strings.EqualFold(loot.LootCLI.SHA256, accepted.CurrentTargetRecheck.LootBridge.LootCLI.SHA256) && strings.EqualFold(loot.Libloot.SHA256, accepted.CurrentTargetRecheck.LootBridge.Libloot.SHA256) && strings.EqualFold(loot.Qt6Core.SHA256, accepted.CurrentTargetRecheck.LootBridge.Qt6Core.SHA256)
	if !r.LootBridgeIdentityMatched {
		return r, errors.New("formal failure LOOT bridge drift")
	}
	entries, beforeBytes, beforeSHA, err := readCanonicalMO2Modlist(formalModlist, p.CanonicalModlistHeader)
	if err != nil {
		return r, err
	}
	if !strings.EqualFold(beforeSHA, accepted.CurrentModlistSHA256) {
		return r, errors.New("formal failure current modlist drift")
	}
	proposed := buildProposedFormalModlist(beforeBytes, p.CanonicalModlistHeader, accepted.CandidateModlistEntry)
	if !strings.EqualFold(hashx.Bytes(proposed), accepted.ProposedModlistSHA256) {
		return r, errors.New("formal failure proposed modlist drift")
	}
	if !absent(accepted.CandidateModPath) || !absent(formalTemp) || !absent(journalPath) || !absent(backupPath) {
		return r, errors.New("formal failure artifact path occupied")
	}
	dirs, files, err := formalCandidateWriteSet(accepted.CandidateModPath, p.CandidateOwnerMarker, prep.Plan)
	if err != nil {
		return r, err
	}
	allowed := append(append([]string{}, dirs...), files...)
	allowed = append(allowed, formalTemp, formalModlist)
	allowed = uniqueSortedFold(allowed)
	if !samePathSet(allowed, accepted.ProspectiveMO2WriteSet) {
		return r, errors.New("formal failure write-set differs from RC6 accepted set")
	}
	r.AllowedMO2Writes = allowed
	rec := newQualificationRecorder(accepted.MO2Root, allowed)
	if err := filex.EnsureNoSymlinkComponents(filepath.Dir(recoveryRoot)); err != nil {
		return r, err
	}
	if err := os.MkdirAll(recoveryRoot, 0o700); err != nil {
		return r, err
	}
	if err := filex.EnsureNoSymlinkComponents(recoveryRoot); err != nil {
		return r, err
	}
	if err := writeExclusiveSync(backupPath, beforeBytes, 0o600); err != nil {
		return r, err
	}
	bh, err := hashx.FileStable(backupPath, 3)
	if err != nil || !strings.EqualFold(bh.SHA256, accepted.CurrentModlistSHA256) {
		_ = os.Remove(backupPath)
		return r, errors.New("formal failure backup identity mismatch")
	}
	j := formalRecoveryJournal{SchemaVersion: "modops.v450-formal-activation-recovery-journal.v1", Version: buildinfo.Version, TransactionID: txid, MO2Root: accepted.MO2Root, ModsRoot: accepted.ModsRoot, FormalProfileRoot: accepted.ProfileRoot, FormalModlistPath: formalModlist, CandidateModName: accepted.CandidateModName, CandidateModPath: accepted.CandidateModPath, FormalTempPath: formalTemp, BackupPath: backupPath, BeforeModlistSHA256: accepted.CurrentModlistSHA256, ProposedModlistSHA256: accepted.ProposedModlistSHA256, OwnerMarker: p.CandidateOwnerMarker}
	if err := atomicx.WriteJSON(journalPath, j); err != nil {
		_ = os.Remove(backupPath)
		return r, err
	}
	cp := FormalActivationCanaryPolicy{CandidateOwnerMarker: p.CandidateOwnerMarker}
	cleanupNeeded := true
	defer func() {
		if cleanupNeeded {
			if e := emergencyRecoverFormalActivationIfNeeded(j, cp); e != nil {
				if runErr == nil {
					runErr = e
				} else {
					runErr = fmt.Errorf("%v; rollback: %w", runErr, e)
				}
			}
		}
	}()
	inject := func(w FormalActivationFailurePoint) error {
		if pt == w {
			r.InjectedFailure = true
			return fmt.Errorf("injected formal activation failure: %s", w)
		}
		return nil
	}
	r.RealMO2WriteAttempted = true
	r.CandidateRepositoryWriteAttempted = true
	owner, _ := json.Marshal(map[string]any{"schema_version": "modops.v450-formal-activation-owner.v1", "version": buildinfo.Version, "transaction_id": txid, "artifact_kind": "FORMAL_ACTIVATION_CANARY_MOD", "candidate_mod_name": accepted.CandidateModName})
	owner = append(owner, '\n')
	if err := rec.mkdir(accepted.CandidateModPath); err != nil {
		return r, err
	}
	if err := inject(FailFormalAfterCandidateDir); err != nil {
		return finishFormalInjectedFailure(r, j, cp, rec, current, accepted, prep, entries, beforeBytes, recoveryRoot, pt, err)
	}
	if err := formalRecordCreateSync(rec, filepath.Join(accepted.CandidateModPath, p.CandidateOwnerMarker), owner); err != nil {
		return r, err
	}
	for _, d := range dirs {
		if samePathFold(d, accepted.CandidateModPath) {
			continue
		}
		if err := rec.mkdir(d); err != nil {
			return r, err
		}
	}
	for i, e := range prep.Plan.Entries {
		b, err := os.ReadFile(filepath.Join(prep.StagingRoot, filepath.FromSlash(e.ArchivePath)))
		if err != nil {
			return r, err
		}
		if err := formalRecordCreateSync(rec, filepath.Join(accepted.CandidateModPath, filepath.FromSlash(e.TargetPath)), b); err != nil {
			return r, err
		}
		if i == 0 {
			if err := inject(FailFormalAfterFirstFile); err != nil {
				return finishFormalInjectedFailure(r, j, cp, rec, current, accepted, prep, entries, beforeBytes, recoveryRoot, pt, err)
			}
		}
	}
	if err := validateFormalCandidatePayload(accepted.CandidateModPath, prep.Plan, prep.StagingRoot); err != nil {
		return r, err
	}
	r.CandidatePayloadValidated = true
	if err := inject(FailFormalAfterExtraction); err != nil {
		return finishFormalInjectedFailure(r, j, cp, rec, current, accepted, prep, entries, beforeBytes, recoveryRoot, pt, err)
	}
	r.FormalProfileWriteAttempted = true
	beforeInfo, err := os.Lstat(formalModlist)
	if err != nil {
		return r, err
	}
	if !beforeInfo.Mode().IsRegular() || beforeInfo.Mode()&os.ModeSymlink != 0 {
		return r, errors.New("formal failure modlist unsafe")
	}
	if err := rec.mark(formalTemp); err != nil {
		return r, err
	}
	if err := writeExclusiveSync(formalTemp, proposed, beforeInfo.Mode().Perm()); err != nil {
		return r, err
	}
	if err := inject(FailFormalAfterTempPrepare); err != nil {
		return finishFormalInjectedFailure(r, j, cp, rec, current, accepted, prep, entries, beforeBytes, recoveryRoot, pt, err)
	}
	r.ModActivationAttempted = true
	if err := rec.mark(formalModlist); err != nil {
		return r, err
	}
	if err := atomicx.ReplacePrepared(formalTemp, formalModlist); err != nil {
		return r, err
	}
	activeEntries, activeBytes, activeSHA, err := readCanonicalMO2Modlist(formalModlist, p.CanonicalModlistHeader)
	if err != nil {
		return r, err
	}
	if !bytes.Equal(activeBytes, proposed) || !strings.EqualFold(activeSHA, accepted.ProposedModlistSHA256) {
		return r, errors.New("formal failure active modlist mismatch")
	}
	r.ActiveProposedModlistObserved = true
	cnt := 0
	for _, e := range activeEntries {
		if strings.EqualFold(e.Name, accepted.CandidateModName) {
			cnt++
			if e.Prefix == "+" {
				r.CandidateEnabledObserved = true
			}
		}
	}
	if cnt != 1 || !r.CandidateEnabledObserved || len(activeEntries) != len(entries)+1 || !orderedSuffixEqual(entries, activeEntries[1:]) {
		return r, errors.New("formal failure active candidate validation mismatch")
	}
	if err := inject(FailFormalAfterModlistReplace); err != nil {
		return finishFormalInjectedFailure(r, j, cp, rec, current, accepted, prep, entries, beforeBytes, recoveryRoot, pt, err)
	}
	if pt == FailFormalValidation {
		r.InjectedFailure = true
		return finishFormalInjectedFailure(r, j, cp, rec, current, accepted, prep, entries, beforeBytes, recoveryRoot, pt, errors.New("injected formal activation validation failure"))
	}
	if pt == FailFormalProcessInterrupt {
		r.InjectedFailure = true
		r.RecoveryUsed = true
		return finishFormalInjectedFailure(r, j, cp, rec, current, accepted, prep, entries, beforeBytes, recoveryRoot, pt, errors.New("simulated process interruption"))
	}
	if pt == FailFormalRollbackInterrupt {
		r.InjectedFailure = true
		r.RecoveryUsed = true // restore only the formal modlist, then interrupt before candidate/recovery cleanup.
		curInfo, err := os.Lstat(formalModlist)
		if err != nil {
			return r, err
		}
		if err := writeExclusiveSync(formalTemp, beforeBytes, curInfo.Mode().Perm()); err != nil {
			return r, err
		}
		if err := atomicx.ReplacePrepared(formalTemp, formalModlist); err != nil {
			return r, err
		}
		return finishFormalInjectedFailure(r, j, cp, rec, current, accepted, prep, entries, beforeBytes, recoveryRoot, pt, errors.New("simulated rollback interruption"))
	}
	return r, errors.New("formal failure scenario reached end without injection")
}

func formalRollbackArtifactsRemain(j formalRecoveryJournal) bool {
	journalPath := filepath.Join(filepath.Dir(j.BackupPath), j.TransactionID+".json")
	return !absent(j.CandidateModPath) || !absent(j.FormalTempPath) || !absent(j.BackupPath) || !absent(journalPath)
}

func emergencyRecoverFormalActivationIfNeeded(j formalRecoveryJournal, p FormalActivationCanaryPolicy) error {
	// The primary injected-failure handler performs rollback synchronously.  The
	// deferred path is emergency cleanup only.  Once candidate/temp/backup/journal
	// artifacts are all gone, a second recovery attempt would try to re-open the
	// intentionally deleted backup and can turn a successful rollback into a false
	// failure.  Event 60 (RC9) exposed exactly that double-cleanup defect.
	if !formalRollbackArtifactsRemain(j) {
		return nil
	}
	return recoverFormalActivation(j, p)
}

func finishFormalInjectedFailure(r FormalActivationFailureScenarioReport, j formalRecoveryJournal, cp FormalActivationCanaryPolicy, rec *qualificationRecorder, before modarchive.TargetPreflightReport, accepted FormalActivationPreflightReport, prep modarchive.Prepared, entries []OrderedModlistEntry, beforeBytes []byte, recoveryRoot string, pt FormalActivationFailurePoint, injected error) (FormalActivationFailureScenarioReport, error) {
	if !r.InjectedFailure {
		r.InjectedFailure = true
	}
	var rollbackErr error
	if r.RecoveryUsed {
		// Interruption scenarios qualify the independent recovery path by re-reading
		// and validating the persisted journal instead of trusting in-memory state.
		rollbackErr = recoverFormalFailureJournalFromDisk(filepath.Join(filepath.Dir(j.BackupPath), j.TransactionID+".json"), accepted, cp)
	} else {
		rollbackErr = recoverFormalActivation(j, cp)
	}
	if rollbackErr != nil {
		return r, fmt.Errorf("%v; rollback/recovery failed: %w", injected, rollbackErr)
	}
	r.RollbackSucceeded = true
	r.TransactionResult = "EXPECTED_FAILURE_ROLLED_BACK"
	r.CandidateModRemoved = absent(j.CandidateModPath)
	r.FormalTempRemoved = absent(j.FormalTempPath)
	r.RecoveryJournalRemoved = absent(filepath.Join(filepath.Dir(j.BackupPath), j.TransactionID+".json"))
	r.BackupRemoved = absent(j.BackupPath)
	_, restored, restoredSHA, err := readCanonicalMO2Modlist(j.FormalModlistPath, "# This file was automatically generated by Mod Organizer.")
	if err != nil {
		return r, err
	}
	if !bytes.Equal(restored, beforeBytes) || !strings.EqualFold(restoredSHA, accepted.CurrentModlistSHA256) {
		return r, errors.New("formal failure rollback did not restore exact modlist bytes")
	}
	after, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: accepted.GameRoot, MO2Root: accepted.MO2Root, ProfileName: accepted.ProfileName, ProfileRoot: accepted.ProfileRoot, ModsRoot: accepted.ModsRoot, OverwriteRoot: accepted.OverwriteRoot, Archive: prep})
	if err != nil {
		return r, err
	}
	r.BlockedProcessesAfter = append([]string(nil), after.ProcessInventory.ActiveBlocked...)
	r.AfterFormalProfileSHA256 = after.FormalProfileSnapshot.Digest
	r.AfterOverwriteSHA256 = after.OverwriteSnapshot.Digest
	r.AfterModsInventorySHA256 = after.ModsTopLevelInventory.Digest
	r.FormalProfileUnchanged = strings.EqualFold(before.FormalProfileSnapshot.Digest, after.FormalProfileSnapshot.Digest) && strings.EqualFold(after.FormalProfileSnapshot.Digest, accepted.BeforeFormalProfileSHA256)
	r.OverwriteUnchanged = strings.EqualFold(before.OverwriteSnapshot.Digest, after.OverwriteSnapshot.Digest) && strings.EqualFold(after.OverwriteSnapshot.Digest, accepted.BeforeOverwriteSHA256)
	r.ModsInventoryUnchanged = strings.EqualFold(before.ModsTopLevelInventory.Digest, after.ModsTopLevelInventory.Digest) && strings.EqualFold(after.ModsTopLevelInventory.Digest, accepted.BeforeModsInventorySHA256)
	r.ObservedMO2Writes = rec.sortedObserved()
	r.MO2WriteSetWithinAllowed = rec.withinAllowed()
	if !r.CandidateModRemoved || !r.FormalTempRemoved || !r.RecoveryJournalRemoved || !r.BackupRemoved || !r.FormalProfileUnchanged || !r.OverwriteUnchanged || !r.ModsInventoryUnchanged || len(r.BlockedProcessesAfter) != 0 || !r.MO2WriteSetWithinAllowed {
		return r, errors.New("formal failure rollback postconditions failed")
	}
	_ = entries
	_ = recoveryRoot
	return r, nil
}

func FormalActivationFailureMatrixMarkdown(r FormalActivationFailureMatrixReport) string {
	return fmt.Sprintf("# v4.5.0 RC10 Formal Profile Activation Failure-Injection + Recovery Requalification\n\n- Passed: `%t`\n- Failure injection: `%d/%d PASS`\n- Recovery used scenarios: `%d`\n- Protected targets unchanged: `%t`\n- Production activation authorised: `false`\n- LOOT sort/apply: `false`\n", r.Passed, r.ScenariosPassed, r.ScenarioCount, r.RecoveryUsedScenarios, r.AllProtectedTargetsUnchanged)
}

func VerifyFormalFailureContracts(root string) error {
	_, err := loadFormalActivationFailurePolicy(root)
	return err
}

// Ensure stable ordering when audit code serializes expected path sets.
func sortedFormalFailurePoints(in []string) []string {
	out := append([]string(nil), in...)
	sort.Strings(out)
	return out
}

func recoverFormalFailureJournalFromDisk(journalPath string, accepted FormalActivationPreflightReport, cp FormalActivationCanaryPolicy) error {
	if err := filex.EnsureNoSymlinkComponents(filepath.Dir(journalPath)); err != nil {
		return err
	}
	var j formalRecoveryJournal
	if err := jsonx.ReadFile(journalPath, 1<<20, &j, true); err != nil {
		return err
	}
	if j.SchemaVersion != "modops.v450-formal-activation-recovery-journal.v1" || j.Version != buildinfo.Version || !regexpTxID(j.TransactionID) ||
		!samePathFold(j.MO2Root, accepted.MO2Root) || !samePathFold(j.ModsRoot, accepted.ModsRoot) || !samePathFold(j.FormalProfileRoot, accepted.ProfileRoot) ||
		!samePathFold(j.FormalModlistPath, filepath.Join(accepted.ProfileRoot, "modlist.txt")) || !samePathFold(j.CandidateModPath, accepted.CandidateModPath) ||
		j.CandidateModName != accepted.CandidateModName || !samePathFold(j.FormalTempPath, accepted.PlannedFormalTempPath) ||
		!strings.EqualFold(j.BeforeModlistSHA256, accepted.CurrentModlistSHA256) || !strings.EqualFold(j.ProposedModlistSHA256, accepted.ProposedModlistSHA256) || j.OwnerMarker != cp.CandidateOwnerMarker {
		return errors.New("persisted formal failure journal binding mismatch")
	}
	if filepath.Base(journalPath) != j.TransactionID+".json" || filepath.Dir(j.BackupPath) != filepath.Dir(journalPath) || filepath.Base(j.BackupPath) != j.TransactionID+"-modlist.before.bin" || pathWithin(accepted.MO2Root, j.BackupPath) {
		return errors.New("persisted formal failure recovery path binding mismatch")
	}
	return recoverFormalActivation(j, cp)
}

type FormalActivationFailureRecoveryReport struct {
	SchemaVersion       string `json:"schema_version"`
	Version             string `json:"version"`
	Recovered           bool   `json:"recovered"`
	TransactionID       string `json:"transaction_id"`
	JournalPath         string `json:"journal_path"`
	CandidateRemoved    bool   `json:"candidate_removed"`
	FormalTempRemoved   bool   `json:"formal_temp_removed"`
	ModlistRestored     bool   `json:"modlist_restored"`
	BackupRemoved       bool   `json:"backup_removed"`
	JournalRemoved      bool   `json:"journal_removed"`
	RecoveryRootRemoved bool   `json:"recovery_root_removed"`
}

func RecoverFormalActivationFailure(root string, accepted FormalActivationPreflightReport) (FormalActivationFailureRecoveryReport, error) {
	p, err := loadFormalActivationFailurePolicy(root)
	if err != nil {
		return FormalActivationFailureRecoveryReport{}, err
	}
	if err := validateAcceptedFormalPreflight(accepted); err != nil {
		return FormalActivationFailureRecoveryReport{}, err
	}
	recoveryRoot := filepath.Join(filepath.Dir(root), p.RecoveryDirectoryName)
	if err := filex.EnsureNoSymlinkComponents(recoveryRoot); err != nil {
		return FormalActivationFailureRecoveryReport{}, fmt.Errorf("formal failure recovery root unsafe: %w", err)
	}
	var journals []string
	err = filepath.WalkDir(recoveryRoot, func(path string, d os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		if path == recoveryRoot {
			return nil
		}
		info, err := d.Info()
		if err != nil {
			return err
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return errors.New("symlink in formal failure recovery tree")
		}
		if d.IsDir() {
			return nil
		}
		if strings.HasSuffix(strings.ToLower(d.Name()), ".json") {
			journals = append(journals, path)
		}
		return nil
	})
	if err != nil {
		return FormalActivationFailureRecoveryReport{}, err
	}
	if len(journals) != 1 {
		return FormalActivationFailureRecoveryReport{}, fmt.Errorf("expected exactly one pending formal failure journal, found %d", len(journals))
	}
	journalPath := journals[0]
	if err := filex.EnsureNoSymlinkComponents(filepath.Dir(journalPath)); err != nil {
		return FormalActivationFailureRecoveryReport{}, err
	}
	var j formalRecoveryJournal
	if err := jsonx.ReadFile(journalPath, 1<<20, &j, true); err != nil {
		return FormalActivationFailureRecoveryReport{}, err
	}
	if j.SchemaVersion != "modops.v450-formal-activation-recovery-journal.v1" || j.Version != buildinfo.Version || !regexpTxID(j.TransactionID) || !samePathFold(j.MO2Root, accepted.MO2Root) || !samePathFold(j.ModsRoot, accepted.ModsRoot) || !samePathFold(j.FormalProfileRoot, accepted.ProfileRoot) || !samePathFold(j.FormalModlistPath, filepath.Join(accepted.ProfileRoot, "modlist.txt")) || !samePathFold(j.CandidateModPath, accepted.CandidateModPath) || j.CandidateModName != accepted.CandidateModName || !samePathFold(j.FormalTempPath, accepted.PlannedFormalTempPath) || !strings.EqualFold(j.BeforeModlistSHA256, accepted.CurrentModlistSHA256) || !strings.EqualFold(j.ProposedModlistSHA256, accepted.ProposedModlistSHA256) || j.OwnerMarker != p.CandidateOwnerMarker {
		return FormalActivationFailureRecoveryReport{}, errors.New("pending formal failure journal does not match accepted RC6 transaction candidate")
	}
	if filepath.Dir(j.BackupPath) != filepath.Dir(journalPath) || filepath.Base(j.BackupPath) != j.TransactionID+"-modlist.before.bin" || filepath.Base(journalPath) != j.TransactionID+".json" || pathWithin(accepted.MO2Root, j.BackupPath) {
		return FormalActivationFailureRecoveryReport{}, errors.New("pending formal failure recovery artifact binding mismatch")
	}
	cp := FormalActivationCanaryPolicy{CandidateOwnerMarker: p.CandidateOwnerMarker}
	if err := recoverFormalActivation(j, cp); err != nil {
		return FormalActivationFailureRecoveryReport{}, err
	}
	scenarioDir := filepath.Dir(journalPath)
	_ = os.Remove(scenarioDir)
	_ = os.Remove(recoveryRoot)
	b, err := os.ReadFile(filepath.Join(accepted.ProfileRoot, "modlist.txt"))
	if err != nil {
		return FormalActivationFailureRecoveryReport{}, err
	}
	r := FormalActivationFailureRecoveryReport{SchemaVersion: "modops.v450-formal-activation-failure-recovery.v1", Version: buildinfo.Version, Recovered: true, TransactionID: j.TransactionID, JournalPath: journalPath, CandidateRemoved: absent(accepted.CandidateModPath), FormalTempRemoved: absent(accepted.PlannedFormalTempPath), ModlistRestored: strings.EqualFold(hashx.Bytes(b), accepted.CurrentModlistSHA256), BackupRemoved: absent(j.BackupPath), JournalRemoved: absent(journalPath), RecoveryRootRemoved: absent(recoveryRoot)}
	if !r.CandidateRemoved || !r.FormalTempRemoved || !r.ModlistRestored || !r.BackupRemoved || !r.JournalRemoved {
		return r, errors.New("formal failure recovery postcondition mismatch")
	}
	return r, nil
}
