package activation

import (
	"crypto/sha256"
	"encoding/hex"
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
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modarchive"
)

type ActivationFailurePoint string

const (
	FailAfterQualificationModDir        ActivationFailurePoint = "AFTER_QUALIFICATION_MOD_DIRECTORY_CREATION"
	FailAfterFirstModFile               ActivationFailurePoint = "AFTER_FIRST_MOD_FILE"
	FailAfterQualificationModExtraction ActivationFailurePoint = "AFTER_QUALIFICATION_MOD_EXTRACTION"
	FailAfterQualificationProfileClone  ActivationFailurePoint = "AFTER_QUALIFICATION_PROFILE_CLONE"
	FailAfterActivationModlistWrite     ActivationFailurePoint = "AFTER_ACTIVATION_MODLIST_WRITE"
	FailActivationValidation            ActivationFailurePoint = "VALIDATION_FAILURE"
	FailActivationProcessInterrupt      ActivationFailurePoint = "SIMULATED_PROCESS_INTERRUPTION"
	FailActivationRollbackInterrupt     ActivationFailurePoint = "ROLLBACK_INTERRUPTION"
)

type FailurePolicy struct {
	SchemaVersion                     string                   `json:"schema_version"`
	Phase                             string                   `json:"phase"`
	QualificationModPrefix            string                   `json:"qualification_mod_prefix"`
	QualificationProfilePrefix        string                   `json:"qualification_profile_prefix"`
	ProfileCopyExcludedDirectories    []string                 `json:"profile_copy_excluded_directories"`
	RealMO2WriteScope                 string                   `json:"real_mo2_write_scope"`
	ModActivationScope                string                   `json:"mod_activation_scope"`
	FormalProfileWriteAuthorized      bool                     `json:"formal_profile_write_authorized"`
	ProductionModActivationAuthorized bool                     `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized       bool                     `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized          bool                     `json:"load_order_apply_authorized"`
	CloudCallsAuthorized              bool                     `json:"cloud_calls_authorized"`
	FailurePoints                     []ActivationFailurePoint `json:"failure_points"`
	RecoveryRequiredPoints            []ActivationFailurePoint `json:"recovery_required_points"`
	PackageLocalFixture               struct {
		Filename     string `json:"filename"`
		RelativePath string `json:"relative_path"`
		SizeBytes    int64  `json:"size_bytes"`
		SHA256       string `json:"sha256"`
	} `json:"package_local_fixture"`
}

type ActivationFailureScenarioReport struct {
	Scenario                          ActivationFailurePoint `json:"scenario"`
	GeneratedAt                       time.Time              `json:"generated_at"`
	TransactionID                     string                 `json:"transaction_id"`
	ExpectedFailure                   bool                   `json:"expected_failure"`
	InjectedFailure                   bool                   `json:"injected_failure"`
	InjectedError                     string                 `json:"injected_error,omitempty"`
	TransactionResult                 string                 `json:"transaction_result"`
	TargetPreflightLockMatched        bool                   `json:"target_preflight_lock_matched"`
	RC4AcceptanceParentLocked         bool                   `json:"rc4_acceptance_parent_locked"`
	PackageLocalArchiveOnly           bool                   `json:"package_local_archive_only"`
	ArchiveContentLockMatched         bool                   `json:"archive_content_lock_matched"`
	InstallPlanLockMatched            bool                   `json:"install_plan_lock_matched"`
	LootBridgeIdentityMatched         bool                   `json:"loot_bridge_identity_matched"`
	QualificationMod                  string                 `json:"qualification_mod"`
	QualificationProfile              string                 `json:"qualification_profile"`
	RecoveryJournalPath               string                 `json:"recovery_journal_path"`
	RecoveryUsed                      bool                   `json:"recovery_used"`
	AllowedMO2Writes                  []string               `json:"allowed_mo2_writes"`
	ObservedMO2Writes                 []string               `json:"observed_mo2_writes"`
	MO2WriteSetWithinAllowed          bool                   `json:"mo2_write_set_within_allowed"`
	SourceArchiveIdentityStable       bool                   `json:"source_archive_identity_stable"`
	ActivationWriteAttempted          bool                   `json:"activation_write_attempted"`
	QualificationValidationPassed     bool                   `json:"qualification_validation_passed"`
	DisposableModlistEntryCount       int                    `json:"disposable_modlist_entry_count"`
	DisposableModlistEnabled          bool                   `json:"disposable_modlist_enabled"`
	DisposableModlistStats            ListStats              `json:"disposable_modlist_stats"`
	RollbackSucceeded                 bool                   `json:"rollback_succeeded"`
	QualificationModRemoved           bool                   `json:"qualification_mod_removed"`
	QualificationProfileRemoved       bool                   `json:"qualification_profile_removed"`
	RecoveryJournalRemoved            bool                   `json:"recovery_journal_removed"`
	BeforeFormalProfileSHA256         string                 `json:"before_formal_profile_sha256"`
	AfterFormalProfileSHA256          string                 `json:"after_formal_profile_sha256"`
	BeforeOverwriteSHA256             string                 `json:"before_overwrite_sha256"`
	AfterOverwriteSHA256              string                 `json:"after_overwrite_sha256"`
	BeforeModsTopLevelSHA256          string                 `json:"before_mods_top_level_sha256"`
	AfterModsTopLevelSHA256           string                 `json:"after_mods_top_level_sha256"`
	FormalProfileUnchanged            bool                   `json:"formal_profile_unchanged"`
	OverwriteUnchanged                bool                   `json:"overwrite_unchanged"`
	ModsInventoryUnchanged            bool                   `json:"mods_inventory_unchanged"`
	BlockedProcessesBefore            []string               `json:"blocked_processes_before"`
	BlockedProcessesAfter             []string               `json:"blocked_processes_after"`
	RealMO2WriteAttempted             bool                   `json:"real_mo2_write_attempted"`
	RealMO2WriteScope                 string                 `json:"real_mo2_write_scope"`
	FormalProfileWriteAttempted       bool                   `json:"formal_profile_write_attempted"`
	ModActivationAttempted            bool                   `json:"mod_activation_attempted"`
	ModActivationScope                string                 `json:"mod_activation_scope"`
	ProductionModActivationAuthorized bool                   `json:"production_mod_activation_authorized"`
	LootCandidateSortExecuted         bool                   `json:"loot_candidate_sort_executed"`
	LoadOrderApplied                  bool                   `json:"load_order_applied"`
	CloudCallsMade                    bool                   `json:"cloud_calls_made"`
	Problems                          []string               `json:"problems,omitempty"`
}

type ActivationFailureMatrixReport struct {
	SchemaVersion                      string                            `json:"schema_version"`
	Version                            string                            `json:"version"`
	GeneratedAt                        time.Time                         `json:"generated_at"`
	Passed                             bool                              `json:"passed"`
	Phase                              string                            `json:"phase"`
	ScenarioCount                      int                               `json:"scenario_count"`
	ScenariosPassed                    int                               `json:"scenarios_passed"`
	RecoveryUsedScenarios              int                               `json:"recovery_used_scenarios"`
	Scenarios                          []ActivationFailureScenarioReport `json:"scenarios"`
	AllExpectedFailuresRolledBack      bool                              `json:"all_expected_failures_rolled_back"`
	AllTargetPreflightLocksMatched     bool                              `json:"all_target_preflight_locks_matched"`
	AllRC4AcceptanceParentLocksMatched bool                              `json:"all_rc4_acceptance_parent_locks_matched"`
	AllArchiveLocksMatched             bool                              `json:"all_archive_locks_matched"`
	AllInstallPlanLocksMatched         bool                              `json:"all_install_plan_locks_matched"`
	AllLootBridgeLocksMatched          bool                              `json:"all_loot_bridge_locks_matched"`
	AllMO2WriteSetsWithinAllowed       bool                              `json:"all_mo2_write_sets_within_allowed"`
	AllSourceIdentitiesStable          bool                              `json:"all_source_identities_stable"`
	AllDisposableArtifactsRemoved      bool                              `json:"all_disposable_artifacts_removed"`
	AllRecoveryJournalsRemoved         bool                              `json:"all_recovery_journals_removed"`
	AllProtectedTargetsUnchanged       bool                              `json:"all_protected_targets_unchanged"`
	AllBlockedProcessInventoriesZero   bool                              `json:"all_blocked_process_inventories_zero"`
	RealMO2WriteAttempted              bool                              `json:"real_mo2_write_attempted"`
	RealMO2WriteScope                  string                            `json:"real_mo2_write_scope"`
	ModActivationAttempted             bool                              `json:"mod_activation_attempted"`
	ModActivationScope                 string                            `json:"mod_activation_scope"`
	FormalProfileWriteAttempted        bool                              `json:"formal_profile_write_attempted"`
	ProductionModActivationAuthorized  bool                              `json:"production_mod_activation_authorized"`
	LootCandidateSortExecuted          bool                              `json:"loot_candidate_sort_executed"`
	LoadOrderApplied                   bool                              `json:"load_order_applied"`
	CloudCallsMade                     bool                              `json:"cloud_calls_made"`
	Problems                           []string                          `json:"problems,omitempty"`
}

func ActivationFailurePoints() []ActivationFailurePoint {
	return []ActivationFailurePoint{FailAfterQualificationModDir, FailAfterFirstModFile, FailAfterQualificationModExtraction, FailAfterQualificationProfileClone, FailAfterActivationModlistWrite, FailActivationValidation, FailActivationProcessInterrupt, FailActivationRollbackInterrupt}
}

func loadFailurePolicy(root string) (FailurePolicy, error) {
	var p FailurePolicy
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-activation-failure-injection-policy.json"), 1024*1024, &p, true); err != nil {
		return p, err
	}
	if p.SchemaVersion != "modops.v450-activation-failure-injection-policy.v1" || p.Phase != "ACTIVATION_FAILURE_INJECTION_RECOVERY_QUALIFICATION" || p.QualificationModPrefix != "_ModOpsActivationQualification-" || p.QualificationProfilePrefix != "_ModOpsActivationProfile-" || p.RealMO2WriteScope != "DISPOSABLE_QUALIFICATION_MOD_AND_PROFILE_ONLY" || p.ModActivationScope != "DISPOSABLE_PROFILE_ONLY" || p.FormalProfileWriteAuthorized || p.ProductionModActivationAuthorized || p.LootCandidateSortAuthorized || p.LoadOrderApplyAuthorized || p.CloudCallsAuthorized {
		return p, errors.New("v4.5.0 RC5 activation failure policy mismatch")
	}
	if len(p.ProfileCopyExcludedDirectories) != 2 || !containsFold(p.ProfileCopyExcludedDirectories, "saves") || !containsFold(p.ProfileCopyExcludedDirectories, "_saves") {
		return p, errors.New("RC5 profile save exclusion contract mismatch")
	}
	pts := ActivationFailurePoints()
	if len(p.FailurePoints) != len(pts) {
		return p, errors.New("RC5 failure-point count mismatch")
	}
	for i := range pts {
		if p.FailurePoints[i] != pts[i] {
			return p, fmt.Errorf("RC5 failure-point order mismatch at %d", i)
		}
	}
	if len(p.RecoveryRequiredPoints) != 2 || p.RecoveryRequiredPoints[0] != FailActivationProcessInterrupt || p.RecoveryRequiredPoints[1] != FailActivationRollbackInterrupt {
		return p, errors.New("RC5 recovery-point contract mismatch")
	}
	if p.PackageLocalFixture.Filename != "synthetic-harmless-mod.zip" || filepath.ToSlash(p.PackageLocalFixture.RelativePath) != "fixtures/v440/synthetic-harmless-mod.zip" || p.PackageLocalFixture.SizeBytes != 852 || !strings.EqualFold(p.PackageLocalFixture.SHA256, "C5B958481464A367086F3C958657D50517F9DC1F0A9464BA3D5F079BC7DB51AF") {
		return p, errors.New("RC5 package-local fixture lock mismatch")
	}
	return p, nil
}

func RunActivationFailureMatrix(root string, accepted Report, acceptedRC4EvidenceSHA256, recoveryBase string) (ActivationFailureMatrixReport, error) {
	p, err := loadFailurePolicy(root)
	if err != nil {
		return ActivationFailureMatrixReport{}, err
	}
	out := ActivationFailureMatrixReport{SchemaVersion: "modops.v450-activation-failure-matrix.v1", Version: buildinfo.Version, GeneratedAt: time.Now().UTC(), Phase: p.Phase, RealMO2WriteScope: p.RealMO2WriteScope, ModActivationScope: p.ModActivationScope, Scenarios: []ActivationFailureScenarioReport{}}
	points := ActivationFailurePoints()
	for i, point := range points {
		r, runErr := runActivationFailureScenario(root, p, accepted, acceptedRC4EvidenceSHA256, recoveryBase, i, point)
		out.Scenarios = append(out.Scenarios, r)
		if r.RealMO2WriteAttempted {
			out.RealMO2WriteAttempted = true
		}
		if r.ModActivationAttempted {
			out.ModActivationAttempted = true
		}
		if r.FormalProfileWriteAttempted {
			out.FormalProfileWriteAttempted = true
		}
		if r.ProductionModActivationAuthorized {
			out.ProductionModActivationAuthorized = true
		}
		if r.LootCandidateSortExecuted {
			out.LootCandidateSortExecuted = true
		}
		if r.LoadOrderApplied {
			out.LoadOrderApplied = true
		}
		if r.CloudCallsMade {
			out.CloudCallsMade = true
		}
		if r.RecoveryUsed {
			out.RecoveryUsedScenarios++
		}
		if runErr != nil {
			out.Problems = append(out.Problems, fmt.Sprintf("%s: %v", point, runErr))
			break
		}
		out.ScenariosPassed++
	}
	out.ScenarioCount = len(out.Scenarios)
	full := out.ScenarioCount == len(points)
	out.AllExpectedFailuresRolledBack = full
	out.AllTargetPreflightLocksMatched = full
	out.AllRC4AcceptanceParentLocksMatched = full
	out.AllArchiveLocksMatched = full
	out.AllInstallPlanLocksMatched = full
	out.AllLootBridgeLocksMatched = full
	out.AllMO2WriteSetsWithinAllowed = full
	out.AllSourceIdentitiesStable = full
	out.AllDisposableArtifactsRemoved = full
	out.AllRecoveryJournalsRemoved = full
	out.AllProtectedTargetsUnchanged = full
	out.AllBlockedProcessInventoriesZero = full
	for _, r := range out.Scenarios {
		out.AllExpectedFailuresRolledBack = out.AllExpectedFailuresRolledBack && r.TransactionResult == "EXPECTED_FAILURE_ROLLED_BACK" && r.InjectedFailure && r.RollbackSucceeded
		out.AllTargetPreflightLocksMatched = out.AllTargetPreflightLocksMatched && r.TargetPreflightLockMatched
		out.AllRC4AcceptanceParentLocksMatched = out.AllRC4AcceptanceParentLocksMatched && r.RC4AcceptanceParentLocked
		out.AllArchiveLocksMatched = out.AllArchiveLocksMatched && r.ArchiveContentLockMatched
		out.AllInstallPlanLocksMatched = out.AllInstallPlanLocksMatched && r.InstallPlanLockMatched
		out.AllLootBridgeLocksMatched = out.AllLootBridgeLocksMatched && r.LootBridgeIdentityMatched
		out.AllMO2WriteSetsWithinAllowed = out.AllMO2WriteSetsWithinAllowed && r.MO2WriteSetWithinAllowed
		out.AllSourceIdentitiesStable = out.AllSourceIdentitiesStable && r.SourceArchiveIdentityStable
		out.AllDisposableArtifactsRemoved = out.AllDisposableArtifactsRemoved && r.QualificationModRemoved && r.QualificationProfileRemoved
		out.AllRecoveryJournalsRemoved = out.AllRecoveryJournalsRemoved && r.RecoveryJournalRemoved
		out.AllProtectedTargetsUnchanged = out.AllProtectedTargetsUnchanged && r.FormalProfileUnchanged && r.OverwriteUnchanged && r.ModsInventoryUnchanged
		out.AllBlockedProcessInventoriesZero = out.AllBlockedProcessInventoriesZero && len(r.BlockedProcessesBefore) == 0 && len(r.BlockedProcessesAfter) == 0
	}
	out.Passed = out.ScenariosPassed == len(points) && out.RecoveryUsedScenarios == 2 && out.AllExpectedFailuresRolledBack && out.AllTargetPreflightLocksMatched && out.AllRC4AcceptanceParentLocksMatched && out.AllArchiveLocksMatched && out.AllInstallPlanLocksMatched && out.AllLootBridgeLocksMatched && out.AllMO2WriteSetsWithinAllowed && out.AllSourceIdentitiesStable && out.AllDisposableArtifactsRemoved && out.AllRecoveryJournalsRemoved && out.AllProtectedTargetsUnchanged && out.AllBlockedProcessInventoriesZero && out.RealMO2WriteAttempted && out.ModActivationAttempted && !out.FormalProfileWriteAttempted && !out.ProductionModActivationAuthorized && !out.LootCandidateSortExecuted && !out.LoadOrderApplied && !out.CloudCallsMade
	if !out.Passed {
		return out, errors.New("activation failure-injection matrix did not satisfy all gates")
	}
	return out, nil
}

func runActivationFailureScenario(root string, p FailurePolicy, accepted Report, acceptedRC4EvidenceSHA256, recoveryBase string, index int, point ActivationFailurePoint) (ActivationFailureScenarioReport, error) {
	txid := failureTxID(acceptedRC4EvidenceSHA256, index, point)
	modRoot := filepath.Join(accepted.ModsRoot, p.QualificationModPrefix+txid)
	profileRoot := filepath.Join(accepted.MO2Root, "profiles", p.QualificationProfilePrefix+txid)
	scenarioDir := filepath.Join(recoveryBase, fmt.Sprintf("%02d-%s", index+1, strings.ToLower(string(point))))
	journal := filepath.Join(scenarioDir, txid+".json")
	r := ActivationFailureScenarioReport{Scenario: point, GeneratedAt: time.Now().UTC(), TransactionID: txid, ExpectedFailure: true, RC4AcceptanceParentLocked: true, PackageLocalArchiveOnly: true, QualificationMod: modRoot, QualificationProfile: profileRoot, RecoveryJournalPath: journal, RealMO2WriteScope: p.RealMO2WriteScope, ModActivationScope: p.ModActivationScope, ProductionModActivationAuthorized: false, LootCandidateSortExecuted: false, LoadOrderApplied: false, CloudCallsMade: false}
	if !accepted.Passed || !accepted.ProtectedTargetsUnchanged || len(accepted.Modlist.ParseProblems) != 0 || len(accepted.Modlist.DuplicateNames) != 0 {
		return r, errors.New("accepted RC3 target report incomplete for RC5")
	}
	if !within(accepted.ModsRoot, modRoot) || !within(filepath.Join(accepted.MO2Root, "profiles"), profileRoot) || !absent(modRoot) || !absent(profileRoot) {
		return r, errors.New("RC5 derived disposable path unsafe or occupied")
	}
	stage, err := os.MkdirTemp("", "modops-v450-rc5-failure-*")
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
		return r, errors.New("RC5 fixture size/type mismatch")
	}
	fh, err := hashx.FileStable(fixture, 3)
	if err != nil {
		return r, err
	}
	if !strings.EqualFold(fh.SHA256, p.PackageLocalFixture.SHA256) {
		return r, errors.New("RC5 fixture hash mismatch")
	}
	prep, err := modarchive.Prepare(fixture, filepath.Join(stage, "archive"))
	if err != nil {
		return r, err
	}
	r.ArchiveContentLockMatched = modarchive.SameContentIdentity(prep.IdentityBefore, accepted.BeforeTarget.Archive)
	r.InstallPlanLockMatched = modarchive.SameInstallPlan(prep.Plan, accepted.BeforeTarget.InstallPlan)
	if !r.ArchiveContentLockMatched || !r.InstallPlanLockMatched {
		return r, errors.New("RC5 archive/install plan drift from RC3 lineage")
	}
	current, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: accepted.GameRoot, MO2Root: accepted.MO2Root, ProfileName: accepted.ProfileName, ProfileRoot: accepted.ProfileRoot, ModsRoot: accepted.ModsRoot, OverwriteRoot: accepted.OverwriteRoot, Archive: prep})
	if err != nil {
		return r, err
	}
	r.BlockedProcessesBefore = append([]string(nil), current.ProcessInventory.ActiveBlocked...)
	if !sameAcceptedTarget(current, accepted.BeforeTarget) {
		return r, errors.New("RC5 target drifted since accepted RC3 preflight")
	}
	r.TargetPreflightLockMatched = true
	r.BeforeFormalProfileSHA256 = current.FormalProfileSnapshot.Digest
	r.BeforeOverwriteSHA256 = current.OverwriteSnapshot.Digest
	r.BeforeModsTopLevelSHA256 = current.ModsTopLevelInventory.Digest
	activePolicy, err := LoadPolicy(root)
	if err != nil {
		return r, err
	}
	loot, err := verifyLootBridge(accepted.MO2Root, activePolicy)
	if err != nil {
		return r, err
	}
	r.LootBridgeIdentityMatched = loot.Passed && strings.EqualFold(loot.LootCLI.SHA256, accepted.LootBridge.LootCLI.SHA256) && strings.EqualFold(loot.Libloot.SHA256, accepted.LootBridge.Libloot.SHA256) && strings.EqualFold(loot.Qt6Core.SHA256, accepted.LootBridge.Qt6Core.SHA256)
	if !r.LootBridgeIdentityMatched {
		return r, errors.New("RC5 LOOT bridge identity drift")
	}
	profileFiles, err := qualificationProfileFiles(accepted.ProfileRoot, p.ProfileCopyExcludedDirectories)
	if err != nil {
		return r, err
	}
	dirs, files, err := qualificationWriteSet(accepted.MO2Root, modRoot, profileRoot, prep.Plan, profileFiles)
	if err != nil {
		return r, err
	}
	allowed := append(append([]string(nil), dirs...), files...)
	sort.Strings(allowed)
	r.AllowedMO2Writes = allowed
	rec := newQualificationRecorder(accepted.MO2Root, allowed)
	if strings.TrimSpace(journal) == "" {
		return r, errors.New("RC5 recovery journal path missing")
	}
	if err := os.MkdirAll(filepath.Dir(journal), 0o700); err != nil {
		return r, err
	}
	if _, err := os.Lstat(journal); !os.IsNotExist(err) {
		if err == nil {
			return r, errors.New("RC5 recovery journal exists")
		}
		return r, err
	}
	j := activationFailureJournal{SchemaVersion: "modops.v450-activation-failure-recovery-journal.v1", Version: buildinfo.Version, TransactionID: txid, MO2Root: accepted.MO2Root, ModsRoot: accepted.ModsRoot, ProfilesRoot: filepath.Join(accepted.MO2Root, "profiles"), QualificationMod: modRoot, QualificationProfile: profileRoot, FormalProfile: accepted.ProfileRoot, FormalProfileWriteAuthorized: false, ProductionActivationAuthorized: false}
	if err := atomicx.WriteJSON(journal, j); err != nil {
		return r, err
	}
	r.RealMO2WriteAttempted = true
	injected := func(at ActivationFailurePoint) error {
		if point == at {
			r.InjectedFailure = true
			e := fmt.Errorf("injected failure: %s", point)
			r.InjectedError = e.Error()
			return e
		}
		return nil
	}
	owner := func(kind string) []byte {
		b, _ := json.Marshal(map[string]any{"schema_version": "modops.v450-activation-owner.v1", "version": buildinfo.Version, "transaction_id": txid, "artifact_kind": kind})
		return append(b, '\n')
	}
	runErr := func() error {
		if err := rec.mkdir(modRoot); err != nil {
			return err
		}
		if err := rec.create(filepath.Join(modRoot, ".modops-activation-owner.json"), owner("QUALIFICATION_MOD")); err != nil {
			return err
		}
		if err := injected(FailAfterQualificationModDir); err != nil {
			return err
		}
		for _, d := range dirs {
			if samePathFold(d, modRoot) || samePathFold(d, profileRoot) || !within(modRoot, d) {
				continue
			}
			if err := rec.mkdir(d); err != nil {
				return err
			}
		}
		for i, e := range prep.Plan.Entries {
			src := filepath.Join(prep.StagingRoot, filepath.FromSlash(e.ArchivePath))
			b, err := os.ReadFile(src)
			if err != nil {
				return err
			}
			if int64(len(b)) != e.SizeBytes {
				return fmt.Errorf("staged payload size drift: %s", e.ArchivePath)
			}
			if err := rec.create(filepath.Join(modRoot, filepath.FromSlash(e.TargetPath)), b); err != nil {
				return err
			}
			if i == 0 {
				if err := injected(FailAfterFirstModFile); err != nil {
					return err
				}
			}
		}
		if err := injected(FailAfterQualificationModExtraction); err != nil {
			return err
		}
		if err := rec.mkdir(profileRoot); err != nil {
			return err
		}
		if err := rec.create(filepath.Join(profileRoot, ".modops-activation-owner.json"), owner("QUALIFICATION_PROFILE")); err != nil {
			return err
		}
		for _, d := range dirs {
			if samePathFold(d, modRoot) || samePathFold(d, profileRoot) || !within(profileRoot, d) {
				continue
			}
			if err := rec.mkdir(d); err != nil {
				return err
			}
		}
		for _, rel := range profileFiles {
			b, err := os.ReadFile(filepath.Join(accepted.ProfileRoot, filepath.FromSlash(rel)))
			if err != nil {
				return err
			}
			if err := rec.create(filepath.Join(profileRoot, filepath.FromSlash(rel)), b); err != nil {
				return err
			}
		}
		if !absent(filepath.Join(profileRoot, "saves")) || !absent(filepath.Join(profileRoot, "_saves")) {
			return errors.New("RC5 disposable Profile copied prohibited save directory")
		}
		if err := injected(FailAfterQualificationProfileClone); err != nil {
			return err
		}
		modlist := filepath.Join(profileRoot, "modlist.txt")
		b, err := os.ReadFile(modlist)
		if err != nil {
			return err
		}
		b, err = enableDisposableModlist(b, filepath.Base(modRoot))
		if err != nil {
			return err
		}
		r.ActivationWriteAttempted = true
		r.ModActivationAttempted = true
		if err := rec.overwrite(modlist, b); err != nil {
			return err
		}
		if err := injected(FailAfterActivationModlistWrite); err != nil {
			return err
		}
		stats, err := inspectModlist(modlist, filepath.Base(modRoot))
		if err != nil {
			return err
		}
		count, enabled, err := candidateState(modlist, filepath.Base(modRoot))
		if err != nil {
			return err
		}
		r.DisposableModlistStats = stats
		r.DisposableModlistEntryCount = count
		r.DisposableModlistEnabled = enabled
		if point == FailActivationValidation {
			r.InjectedFailure = true
			e := errors.New("injected activation validation failure")
			r.InjectedError = e.Error()
			return e
		}
		if len(stats.ParseProblems) != 0 || len(stats.DuplicateNames) != 0 || stats.EntryCount != accepted.Modlist.EntryCount+1 || stats.EnabledCount != accepted.Modlist.EnabledCount+1 || stats.DisabledCount != accepted.Modlist.DisabledCount || stats.ForeignCount != accepted.Modlist.ForeignCount || count != 1 || !enabled {
			return errors.New("RC5 disposable activation validation failed")
		}
		if absent(filepath.Join(modRoot, "Interface", "ModOpsSyntheticCanary.txt")) {
			return errors.New("RC5 qualification MOD marker missing")
		}
		r.QualificationValidationPassed = true
		if point == FailActivationProcessInterrupt {
			r.InjectedFailure = true
			r.RecoveryUsed = true
			e := errors.New("simulated activation process interruption")
			r.InjectedError = e.Error()
			return e
		}
		return nil
	}()
	r.ObservedMO2Writes = rec.sortedObserved()
	r.MO2WriteSetWithinAllowed = rec.withinAllowed()
	var rollbackErr error
	switch point {
	case FailActivationProcessInterrupt:
		r.RecoveryUsed = true
		rollbackErr = recoverActivationFailureOwned(journal, accepted)
	case FailActivationRollbackInterrupt:
		r.InjectedFailure = true
		r.InjectedError = "injected rollback interruption after disposable Profile removal"
		if err := removeOwnedRoot(profileRoot, txid, "QUALIFICATION_PROFILE"); err != nil {
			rollbackErr = err
		} else {
			r.RecoveryUsed = true
			rollbackErr = recoverActivationFailureOwned(journal, accepted)
		}
	default:
		rollbackErr = rollbackQualificationOwned(txid, modRoot, profileRoot)
		if rollbackErr == nil {
			rollbackErr = removeActivationFailureJournal(journal)
		}
	}
	r.RollbackSucceeded = rollbackErr == nil
	if rollbackErr != nil {
		r.Problems = append(r.Problems, "rollback/recovery: "+rollbackErr.Error())
	}
	if point != FailActivationRollbackInterrupt && runErr == nil {
		r.Problems = append(r.Problems, "expected failure was not injected")
	}
	if runErr != nil && !r.InjectedFailure {
		r.Problems = append(r.Problems, "unexpected transaction error: "+runErr.Error())
	}
	r.QualificationModRemoved = absent(modRoot)
	r.QualificationProfileRemoved = absent(profileRoot)
	r.RecoveryJournalRemoved = absent(journal)
	after, afterErr := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: accepted.GameRoot, MO2Root: accepted.MO2Root, ProfileName: accepted.ProfileName, ProfileRoot: accepted.ProfileRoot, ModsRoot: accepted.ModsRoot, OverwriteRoot: accepted.OverwriteRoot, Archive: prep})
	if afterErr != nil {
		r.Problems = append(r.Problems, "after target preflight: "+afterErr.Error())
	} else {
		r.BlockedProcessesAfter = append([]string(nil), after.ProcessInventory.ActiveBlocked...)
		r.AfterFormalProfileSHA256 = after.FormalProfileSnapshot.Digest
		r.AfterOverwriteSHA256 = after.OverwriteSnapshot.Digest
		r.AfterModsTopLevelSHA256 = after.ModsTopLevelInventory.Digest
		r.FormalProfileUnchanged = after.FormalProfileSnapshot.Digest == accepted.BeforeTarget.FormalProfileSnapshot.Digest
		r.OverwriteUnchanged = after.OverwriteSnapshot.Digest == accepted.BeforeTarget.OverwriteSnapshot.Digest
		r.ModsInventoryUnchanged = after.ModsTopLevelInventory.Digest == accepted.BeforeTarget.ModsTopLevelInventory.Digest
	}
	curID, idErr := modarchive.CaptureIdentity(fixture)
	r.SourceArchiveIdentityStable = idErr == nil && sameConcreteIdentity(prep.IdentityBefore, curID)
	ok := r.InjectedFailure && r.RollbackSucceeded && r.TargetPreflightLockMatched && r.RC4AcceptanceParentLocked && r.ArchiveContentLockMatched && r.InstallPlanLockMatched && r.LootBridgeIdentityMatched && r.MO2WriteSetWithinAllowed && r.SourceArchiveIdentityStable && r.QualificationModRemoved && r.QualificationProfileRemoved && r.RecoveryJournalRemoved && r.FormalProfileUnchanged && r.OverwriteUnchanged && r.ModsInventoryUnchanged && len(r.BlockedProcessesBefore) == 0 && len(r.BlockedProcessesAfter) == 0 && !r.FormalProfileWriteAttempted && !r.ProductionModActivationAuthorized && !r.LootCandidateSortExecuted && !r.LoadOrderApplied && !r.CloudCallsMade
	if point == FailActivationProcessInterrupt || point == FailActivationRollbackInterrupt {
		ok = ok && r.RecoveryUsed
	} else {
		ok = ok && !r.RecoveryUsed
	}
	if ok {
		r.TransactionResult = "EXPECTED_FAILURE_ROLLED_BACK"
		return r, nil
	}
	r.TransactionResult = "FAIL_CLOSED_RECOVERY_INCOMPLETE"
	if runErr != nil && !r.InjectedFailure {
		return r, runErr
	}
	if rollbackErr != nil {
		return r, rollbackErr
	}
	return r, errors.New("RC5 activation failure scenario did not satisfy all gates")
}

type activationFailureJournal struct {
	SchemaVersion                  string `json:"schema_version"`
	Version                        string `json:"version"`
	TransactionID                  string `json:"transaction_id"`
	MO2Root                        string `json:"mo2_root"`
	ModsRoot                       string `json:"mods_root"`
	ProfilesRoot                   string `json:"profiles_root"`
	QualificationMod               string `json:"qualification_mod"`
	QualificationProfile           string `json:"qualification_profile"`
	FormalProfile                  string `json:"formal_profile"`
	FormalProfileWriteAuthorized   bool   `json:"formal_profile_write_authorized"`
	ProductionActivationAuthorized bool   `json:"production_activation_authorized"`
}

func recoverActivationFailureOwned(journal string, accepted Report) error {
	var j activationFailureJournal
	if err := jsonx.ReadFile(journal, 256*1024, &j, true); err != nil {
		return err
	}
	if j.SchemaVersion != "modops.v450-activation-failure-recovery-journal.v1" || j.Version != buildinfo.Version || len(j.TransactionID) != 12 || j.FormalProfileWriteAuthorized || j.ProductionActivationAuthorized {
		return errors.New("RC5 recovery journal identity/boundary mismatch")
	}
	if _, err := hex.DecodeString(j.TransactionID); err != nil {
		return errors.New("RC5 recovery transaction id is not hex")
	}
	expectedProfiles := filepath.Join(accepted.MO2Root, "profiles")
	expectedMod := filepath.Join(accepted.ModsRoot, "_ModOpsActivationQualification-"+j.TransactionID)
	expectedProfile := filepath.Join(expectedProfiles, "_ModOpsActivationProfile-"+j.TransactionID)
	if !samePathFold(j.MO2Root, accepted.MO2Root) || !samePathFold(j.ModsRoot, accepted.ModsRoot) || !samePathFold(j.ProfilesRoot, expectedProfiles) || !samePathFold(j.QualificationMod, expectedMod) || !samePathFold(j.QualificationProfile, expectedProfile) || !samePathFold(j.FormalProfile, accepted.ProfileRoot) {
		return errors.New("RC5 recovery journal path binding mismatch")
	}
	if !within(accepted.ModsRoot, expectedMod) || !within(expectedProfiles, expectedProfile) {
		return errors.New("RC5 recovery derived path escaped canonical root")
	}
	if err := removeOwnedRoot(expectedProfile, j.TransactionID, "QUALIFICATION_PROFILE"); err != nil {
		return err
	}
	if err := removeOwnedRoot(expectedMod, j.TransactionID, "QUALIFICATION_MOD"); err != nil {
		return err
	}
	return removeActivationFailureJournal(journal)
}

func removeActivationFailureJournal(path string) error {
	if err := os.Remove(path); err != nil && !os.IsNotExist(err) {
		return err
	}
	dir := filepath.Dir(path)
	_ = os.Remove(dir)
	return nil
}

func failureTxID(parent string, index int, point ActivationFailurePoint) string {
	sum := sha256.Sum256([]byte(strings.ToUpper(parent) + "\x00" + fmt.Sprintf("%02d", index) + "\x00" + string(point)))
	return hex.EncodeToString(sum[:])[:12]
}

func (r *qualificationRecorder) overwrite(path string, data []byte) error {
	if err := r.mark(path); err != nil {
		return err
	}
	f, err := os.OpenFile(path, os.O_WRONLY|os.O_TRUNC, 0o600)
	if err != nil {
		return err
	}
	_, werr := f.Write(data)
	cerr := f.Close()
	if werr != nil {
		return werr
	}
	return cerr
}
func (r *qualificationRecorder) withinAllowed() bool {
	for k := range r.observed {
		if !r.allowed[k] {
			return false
		}
	}
	return true
}

func ActivationFailureMatrixMarkdown(r ActivationFailureMatrixReport) string {
	return fmt.Sprintf("# Skyrim ModOps TW v4.5.0 RC5 Activation Failure-Injection + Recovery Qualification\n\n- Result: `%t`\n- Scenarios: `%d/%d`\n- Recovery-used scenarios: `%d`\n- Expected failures rolled back: `%t`\n- Protected targets unchanged: `%t`\n- Disposable artifacts removed: `%t`\n- Formal Profile write attempted: `%t`\n- Production activation authorized: `%t`\n- LOOT candidate sort executed: `%t`\n- Cloud calls made: `%t`\n", r.Passed, r.ScenariosPassed, r.ScenarioCount, r.RecoveryUsedScenarios, r.AllExpectedFailuresRolledBack, r.AllProtectedTargetsUnchanged, r.AllDisposableArtifactsRemoved, r.FormalProfileWriteAttempted, r.ProductionModActivationAuthorized, r.LootCandidateSortExecuted, r.CloudCallsMade)
}
