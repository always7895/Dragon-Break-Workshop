package modarchive

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
)

var permanentProcessInventory = collectBlockedProcesses

const (
	PermanentQualificationPrefix = "_ModOpsPermanentQualification-"
	PermanentStagePrefix         = "_ModOpsStage-"
	PermanentInstallReceiptName  = ".modops-install.json"
	PermanentOwnerMarkerName     = ".modops-owner.json"
	PermanentInstallConfirm      = "INSTALL-V440-DISABLED-MOD"
	PermanentUninstallConfirm    = "UNINSTALL-V440-DISABLED-MOD"
)

type PermanentPreflightMode string

const (
	PermanentPreflightQualification PermanentPreflightMode = "QUALIFICATION_SYNTHETIC"
	PermanentPreflightProduction    PermanentPreflightMode = "PRODUCTION_LOCAL_ARCHIVE"
)

type PermanentCandidatePreflightReport struct {
	SchemaVersion                     string             `json:"schema_version"`
	Version                           string             `json:"version"`
	GeneratedAt                       time.Time          `json:"generated_at"`
	Mode                              string             `json:"mode"`
	Passed                            bool               `json:"passed"`
	MO2Root                           string             `json:"mo2_root"`
	ProfileName                       string             `json:"profile_name"`
	ProfileRoot                       string             `json:"profile_root"`
	ModsRoot                          string             `json:"mods_root"`
	OverwriteRoot                     string             `json:"overwrite_root"`
	ModOrganizerExe                   TargetFileIdentity `json:"modorganizer_exe"`
	ModOrganizerIni                   TargetFileIdentity `json:"modorganizer_ini"`
	AcceptedTargetAuthorityMatched    bool               `json:"accepted_target_authority_matched"`
	CoreTargetIdentityMatched         bool               `json:"core_target_identity_matched"`
	Archive                           Identity           `json:"archive_identity"`
	InstallPlan                       Plan               `json:"install_plan"`
	ArchiveIdentityStable             bool               `json:"archive_identity_stable"`
	ModName                           string             `json:"mod_name"`
	ModPath                           string             `json:"mod_path"`
	ModPathAbsent                     bool               `json:"mod_path_absent"`
	CaseInsensitiveNameCollision      bool               `json:"case_insensitive_name_collision"`
	FormalModlistPath                 string             `json:"formal_modlist_path"`
	FormalModlistSHA256               string             `json:"formal_modlist_sha256"`
	FormalModlistEntryAbsent          bool               `json:"formal_modlist_entry_absent"`
	PersistentWriteSet                []string           `json:"persistent_write_set"`
	PersistentWriteSetCount           int                `json:"persistent_write_set_count"`
	MaxPersistentPathLength           int                `json:"max_persistent_path_length"`
	PersistentPathsWithinSafetyBound  bool               `json:"persistent_paths_within_safety_bound"`
	RequiredFreeBytes                 int64              `json:"required_free_bytes"`
	AvailableFreeBytes                uint64             `json:"available_free_bytes"`
	DiskSpaceQualified                bool               `json:"disk_space_qualified"`
	AssetConflicts                    []AssetConflict    `json:"asset_conflicts"`
	AssetConflictPathCount            int                `json:"asset_conflict_path_count"`
	AssetConflictProviderCount        int                `json:"asset_conflict_provider_count"`
	AssetConflictPolicy               string             `json:"asset_conflict_policy"`
	PluginCandidates                  []string           `json:"plugin_candidates"`
	PluginCandidateCount              int                `json:"plugin_candidate_count"`
	PluginPolicy                      string             `json:"plugin_policy"`
	BeforeFormalProfileSHA256         string             `json:"before_formal_profile_sha256"`
	AfterFormalProfileSHA256          string             `json:"after_formal_profile_sha256"`
	BeforeOverwriteSHA256             string             `json:"before_overwrite_sha256"`
	AfterOverwriteSHA256              string             `json:"after_overwrite_sha256"`
	BeforeModsTopLevelSHA256          string             `json:"before_mods_top_level_sha256"`
	AfterModsTopLevelSHA256           string             `json:"after_mods_top_level_sha256"`
	ProtectedReadOnlyTargetsUnchanged bool               `json:"protected_readonly_targets_unchanged"`
	ModsInventoryUnchanged            bool               `json:"mods_inventory_unchanged"`
	BlockedProcessesBefore            []string           `json:"blocked_processes_before"`
	BlockedProcessesAfter             []string           `json:"blocked_processes_after"`
	RealMO2WriteAttempted             bool               `json:"real_mo2_write_attempted"`
	PermanentModInstallAttempted      bool               `json:"permanent_mod_install_attempted"`
	FormalProfileWriteAttempted       bool               `json:"formal_profile_write_attempted"`
	FormalProfileWriteAuthorized      bool               `json:"formal_profile_write_authorized"`
	ModActivationAttempted            bool               `json:"mod_activation_attempted"`
	CloudCallsMade                    bool               `json:"cloud_calls_made"`
	Problems                          []string           `json:"problems,omitempty"`
}

func RunPermanentCandidatePreflight(version string, prep Prepared, current, accepted TargetPreflightReport, modName string, mode PermanentPreflightMode) (PermanentCandidatePreflightReport, error) {
	r := PermanentCandidatePreflightReport{
		SchemaVersion:                "modops.v440-permanent-candidate-preflight.v1",
		Version:                      version,
		GeneratedAt:                  time.Now().UTC(),
		Mode:                         string(mode),
		MO2Root:                      current.MO2Root,
		ProfileName:                  current.ProfileName,
		ProfileRoot:                  current.ProfileRoot,
		ModsRoot:                     current.ModsRoot,
		OverwriteRoot:                current.OverwriteRoot,
		ModOrganizerExe:              current.ModOrganizerExe,
		ModOrganizerIni:              current.ModOrganizerIni,
		Archive:                      prep.IdentityBefore,
		InstallPlan:                  prep.Plan,
		ModName:                      modName,
		AssetConflictPolicy:          "REPORT_ONLY_DISABLED_MOD_NOT_ACTIVATED",
		PluginPolicy:                 "REPORT_ONLY_DISABLED_MOD_NOT_ACTIVATED",
		FormalProfileWriteAuthorized: false,
		RealMO2WriteAttempted:        false,
		PermanentModInstallAttempted: false,
		FormalProfileWriteAttempted:  false,
		ModActivationAttempted:       false,
		CloudCallsMade:               false,
	}
	if !current.Passed || !accepted.Passed {
		return r, errors.New("current or accepted target preflight is not PASS")
	}
	if !sameTargetAuthorityIdentity(current, accepted) {
		return r, errors.New("MO2 authority identity drifted since accepted Windows target")
	}
	r.AcceptedTargetAuthorityMatched = true
	r.CoreTargetIdentityMatched = true
	cleanName, err := validatePermanentModName(modName, mode == PermanentPreflightQualification)
	if err != nil {
		return r, err
	}
	r.ModName = cleanName
	r.ModPath = filepath.Join(current.ModsRoot, cleanName)
	if !pathWithin(current.ModsRoot, r.ModPath) || filepath.Base(r.ModPath) != cleanName {
		return r, errors.New("planned permanent MOD path is not canonical")
	}
	if err := filex.EnsureNoSymlinkComponents(r.ModPath); err != nil {
		return r, fmt.Errorf("planned permanent MOD path safety: %w", err)
	}
	r.CaseInsensitiveNameCollision, err = topLevelNameCollision(current.ModsRoot, cleanName)
	if err != nil {
		return r, err
	}
	r.ModPathAbsent = pathAbsent(r.ModPath)
	if !r.ModPathAbsent || r.CaseInsensitiveNameCollision {
		return r, errors.New("planned permanent MOD name/path already exists or collides case-insensitively")
	}

	proc := permanentProcessInventory()
	if !proc.Evaluated {
		return r, errors.New("Windows process inventory was not evaluated")
	}
	r.BlockedProcessesBefore = append([]string(nil), proc.ActiveBlocked...)
	if len(r.BlockedProcessesBefore) != 0 {
		return r, fmt.Errorf("blocked process active before permanent preflight: %s", strings.Join(r.BlockedProcessesBefore, ", "))
	}

	r.BeforeFormalProfileSHA256 = current.FormalProfileSnapshot.Digest
	r.BeforeOverwriteSHA256 = current.OverwriteSnapshot.Digest
	r.BeforeModsTopLevelSHA256 = current.ModsTopLevelInventory.Digest

	r.FormalModlistPath = filepath.Join(current.ProfileRoot, "modlist.txt")
	modlistAbs, _, err := filex.RequireRegular(r.FormalModlistPath)
	if err != nil {
		return r, fmt.Errorf("formal modlist: %w", err)
	}
	modlistHash, err := hashx.FileStable(modlistAbs, 3)
	if err != nil {
		return r, err
	}
	r.FormalModlistSHA256 = strings.ToUpper(modlistHash.SHA256)
	modlistData, err := os.ReadFile(modlistAbs)
	if err != nil {
		return r, err
	}
	r.FormalModlistEntryAbsent = !modlistMentionsCandidate(modlistData, cleanName)
	if !r.FormalModlistEntryAbsent {
		return r, errors.New("formal modlist already references planned permanent MOD name")
	}

	r.PersistentWriteSet, r.MaxPersistentPathLength, err = persistentFinalWriteSet(current.MO2Root, r.ModPath, prep.Plan)
	if err != nil {
		return r, err
	}
	r.PersistentWriteSetCount = len(r.PersistentWriteSet)
	r.PersistentPathsWithinSafetyBound = r.MaxPersistentPathLength < filex.MaxPortablePath
	if !r.PersistentPathsWithinSafetyBound {
		return r, fmt.Errorf("permanent path length %d exceeds safety bound", r.MaxPersistentPathLength)
	}
	r.RequiredFreeBytes = prep.Plan.TotalBytes + 64*1024*1024
	free, freeErr := diskFreeBytes(current.ModsRoot)
	if freeErr != nil {
		return r, fmt.Errorf("disk free-space query: %w", freeErr)
	}
	r.AvailableFreeBytes = free
	r.DiskSpaceQualified = free >= uint64(r.RequiredFreeBytes)
	if !r.DiskSpaceQualified {
		return r, fmt.Errorf("insufficient free space: have %d need %d", free, r.RequiredFreeBytes)
	}

	r.AssetConflicts, err = scanAssetConflicts(current.ModsRoot, prep.Plan)
	if err != nil {
		return r, err
	}
	for _, c := range r.AssetConflicts {
		if len(c.Providers) > 0 {
			r.AssetConflictPathCount++
			r.AssetConflictProviderCount += len(c.Providers)
		}
	}
	r.PluginCandidates = pluginCandidates(prep.Plan)
	r.PluginCandidateCount = len(r.PluginCandidates)
	if mode == PermanentPreflightQualification {
		if r.AssetConflictProviderCount != 0 {
			return r, errors.New("qualification synthetic archive unexpectedly has asset conflicts")
		}
		if r.PluginCandidateCount != 0 {
			return r, errors.New("qualification synthetic archive unexpectedly contains plugins")
		}
	}

	curArchive, idErr := CaptureIdentity(prep.IdentityBefore.Path)
	r.ArchiveIdentityStable = idErr == nil && sameIdentity(prep.IdentityBefore, curArchive)
	if !r.ArchiveIdentityStable {
		return r, errors.New("source archive identity changed during permanent preflight")
	}

	afterProfile, err := SnapshotTree(current.ProfileRoot)
	if err != nil {
		return r, err
	}
	afterOverwrite, err := SnapshotTree(current.OverwriteRoot)
	if err != nil {
		return r, err
	}
	afterMods, err := snapshotTopLevel(current.ModsRoot)
	if err != nil {
		return r, err
	}
	r.AfterFormalProfileSHA256 = afterProfile.Digest
	r.AfterOverwriteSHA256 = afterOverwrite.Digest
	r.AfterModsTopLevelSHA256 = afterMods.Digest
	r.ProtectedReadOnlyTargetsUnchanged = r.BeforeFormalProfileSHA256 == r.AfterFormalProfileSHA256 && r.BeforeOverwriteSHA256 == r.AfterOverwriteSHA256
	r.ModsInventoryUnchanged = r.BeforeModsTopLevelSHA256 == r.AfterModsTopLevelSHA256
	if !r.ProtectedReadOnlyTargetsUnchanged || !r.ModsInventoryUnchanged {
		return r, errors.New("target changed during read-only permanent preflight")
	}

	endProc := permanentProcessInventory()
	if !endProc.Evaluated {
		return r, errors.New("final Windows process inventory was not evaluated")
	}
	r.BlockedProcessesAfter = append([]string(nil), endProc.ActiveBlocked...)
	if len(r.BlockedProcessesAfter) != 0 {
		return r, fmt.Errorf("blocked process became active during preflight: %s", strings.Join(r.BlockedProcessesAfter, ", "))
	}
	r.Passed = true
	return r, nil
}

func sameTargetAuthorityIdentity(current, accepted TargetPreflightReport) bool {
	return current.MO2Root != "" && samePath(current.GameRoot, accepted.GameRoot) && samePath(current.MO2Root, accepted.MO2Root) &&
		samePath(current.ProfileRoot, accepted.ProfileRoot) && samePath(current.ModsRoot, accepted.ModsRoot) &&
		samePath(current.OverwriteRoot, accepted.OverwriteRoot) && current.ProfileName == accepted.ProfileName &&
		current.ModOrganizerExe.SizeBytes == accepted.ModOrganizerExe.SizeBytes && strings.EqualFold(current.ModOrganizerExe.SHA256, accepted.ModOrganizerExe.SHA256)
}

func sameCoreTargetIdentity(current, accepted TargetPreflightReport) bool {
	return current.MO2Root != "" && samePath(current.MO2Root, accepted.MO2Root) &&
		samePath(current.ProfileRoot, accepted.ProfileRoot) && samePath(current.ModsRoot, accepted.ModsRoot) &&
		samePath(current.OverwriteRoot, accepted.OverwriteRoot) && current.ProfileName == accepted.ProfileName &&
		current.ModOrganizerExe.SizeBytes == accepted.ModOrganizerExe.SizeBytes && strings.EqualFold(current.ModOrganizerExe.SHA256, accepted.ModOrganizerExe.SHA256) &&
		current.ModOrganizerIni.SizeBytes == accepted.ModOrganizerIni.SizeBytes && strings.EqualFold(current.ModOrganizerIni.SHA256, accepted.ModOrganizerIni.SHA256) &&
		current.FormalProfileSnapshot.Digest == accepted.FormalProfileSnapshot.Digest &&
		current.OverwriteSnapshot.Digest == accepted.OverwriteSnapshot.Digest
}

func validatePermanentModName(name string, qualification bool) (string, error) {
	name = strings.TrimSpace(name)
	if name == "" {
		return "", errors.New("MOD name is required")
	}
	clean, err := filex.ValidatePortableRelative(name)
	if err != nil {
		return "", fmt.Errorf("invalid MOD name: %w", err)
	}
	if strings.Contains(clean, "/") {
		return "", errors.New("MOD name must be one filesystem component")
	}
	if strings.HasPrefix(strings.ToLower(clean), "_modops") && !qualification {
		return "", errors.New("production MOD name may not use reserved _ModOps prefix")
	}
	if len(clean) > 100 {
		return "", errors.New("MOD name exceeds 100-byte RC7 bound")
	}
	return clean, nil
}

func topLevelNameCollision(root, name string) (bool, error) {
	entries, err := os.ReadDir(root)
	if err != nil {
		return false, err
	}
	for _, e := range entries {
		if strings.EqualFold(e.Name(), name) {
			return true, nil
		}
	}
	return false, nil
}

func persistentFinalWriteSet(mo2Root, modPath string, plan Plan) ([]string, int, error) {
	if !pathWithin(filepath.Join(mo2Root, "mods"), modPath) {
		return nil, 0, errors.New("MOD path escapes canonical mods root")
	}
	set := map[string]bool{}
	maxLen := 0
	add := func(abs string) error {
		if !pathWithin(mo2Root, abs) {
			return fmt.Errorf("persistent write escapes MO2 root: %s", abs)
		}
		rel, err := filepath.Rel(mo2Root, abs)
		if err != nil {
			return err
		}
		set[filepath.ToSlash(rel)] = true
		if l := len(filepath.Clean(abs)); l > maxLen {
			maxLen = l
		}
		return nil
	}
	addParents := func(abs, boundary string) error {
		if err := add(abs); err != nil {
			return err
		}
		cur := filepath.Dir(abs)
		for !samePath(cur, boundary) && pathWithin(boundary, cur) {
			if err := add(cur); err != nil {
				return err
			}
			cur = filepath.Dir(cur)
		}
		return nil
	}
	if err := add(modPath); err != nil {
		return nil, 0, err
	}
	if err := add(filepath.Join(modPath, PermanentOwnerMarkerName)); err != nil {
		return nil, 0, err
	}
	if err := add(filepath.Join(modPath, PermanentInstallReceiptName)); err != nil {
		return nil, 0, err
	}
	for _, e := range plan.Entries {
		if err := addParents(filepath.Join(modPath, filepath.FromSlash(e.TargetPath)), modPath); err != nil {
			return nil, 0, err
		}
	}
	return sortedKeys(set), maxLen, nil
}

type PermanentFailurePoint string

const (
	PermanentFailNone              PermanentFailurePoint = "NONE"
	PermanentFailAfterStageDir     PermanentFailurePoint = "AFTER_STAGE_DIRECTORY_CREATION"
	PermanentFailAfterFirstFile    PermanentFailurePoint = "AFTER_FIRST_FILE"
	PermanentFailHalfway           PermanentFailurePoint = "EXTRACTION_HALFWAY"
	PermanentFailAfterStaging      PermanentFailurePoint = "AFTER_COMPLETE_STAGING"
	PermanentFailAfterCommit       PermanentFailurePoint = "AFTER_COMMIT_RENAME"
	PermanentFailValidation        PermanentFailurePoint = "VALIDATION_FAILURE_AFTER_COMMIT"
	PermanentFailProcessInterrupt  PermanentFailurePoint = "SIMULATED_PROCESS_INTERRUPTION"
	PermanentFailRollbackInterrupt PermanentFailurePoint = "ROLLBACK_INTERRUPTION"
)

func PermanentFailurePoints() []PermanentFailurePoint {
	return []PermanentFailurePoint{PermanentFailAfterStageDir, PermanentFailAfterFirstFile, PermanentFailHalfway, PermanentFailAfterStaging, PermanentFailAfterCommit, PermanentFailValidation, PermanentFailProcessInterrupt, PermanentFailRollbackInterrupt}
}

type PermanentInstallReport struct {
	SchemaVersion                     string            `json:"schema_version"`
	Version                           string            `json:"version"`
	GeneratedAt                       time.Time         `json:"generated_at"`
	Passed                            bool              `json:"passed"`
	Scenario                          string            `json:"scenario"`
	ExpectedSuccess                   bool              `json:"expected_success"`
	InjectedFailure                   bool              `json:"injected_failure"`
	RecoveryUsed                      bool              `json:"recovery_used"`
	TransactionID                     string            `json:"transaction_id"`
	ModName                           string            `json:"mod_name"`
	StagePath                         string            `json:"stage_path"`
	FinalPath                         string            `json:"final_path"`
	RecoveryJournal                   string            `json:"recovery_journal"`
	InstallResult                     string            `json:"install_result"`
	CommitObserved                    bool              `json:"commit_observed"`
	FinalTreeValidated                bool              `json:"final_tree_validated"`
	CleanupRequested                  bool              `json:"cleanup_requested"`
	CleanupSucceeded                  bool              `json:"cleanup_succeeded"`
	RecoveryJournalRemoved            bool              `json:"recovery_journal_removed"`
	AllowedMO2Writes                  []string          `json:"allowed_mo2_writes"`
	ObservedMO2Writes                 []string          `json:"observed_mo2_writes"`
	MO2WriteSetWithinAllowed          bool              `json:"mo2_write_set_within_allowed"`
	SourceIdentityStable              bool              `json:"source_identity_stable"`
	BeforeFormalProfileSHA256         string            `json:"before_formal_profile_sha256"`
	AfterFormalProfileSHA256          string            `json:"after_formal_profile_sha256"`
	BeforeOverwriteSHA256             string            `json:"before_overwrite_sha256"`
	AfterOverwriteSHA256              string            `json:"after_overwrite_sha256"`
	BeforeModsTopLevel                TopLevelInventory `json:"before_mods_top_level"`
	AfterCommitModsTopLevel           TopLevelInventory `json:"after_commit_mods_top_level"`
	AfterFinalModsTopLevel            TopLevelInventory `json:"after_final_mods_top_level"`
	ProtectedReadOnlyUnchanged        bool              `json:"protected_readonly_unchanged"`
	ModsInventoryExpectedAfterCommit  bool              `json:"mods_inventory_expected_after_commit"`
	ModsInventoryRestoredAfterCleanup bool              `json:"mods_inventory_restored_after_cleanup"`
	BlockedProcessesBefore            []string          `json:"blocked_processes_before"`
	BlockedProcessesAfter             []string          `json:"blocked_processes_after"`
	Archive                           Identity          `json:"archive_identity"`
	InstallPlan                       Plan              `json:"install_plan"`
	RealMO2WriteAttempted             bool              `json:"real_mo2_write_attempted"`
	RealMO2WriteScope                 string            `json:"real_mo2_write_scope"`
	PermanentModInstallAttempted      bool              `json:"permanent_mod_install_attempted"`
	FormalProfileWriteAttempted       bool              `json:"formal_profile_write_attempted"`
	ModActivationAttempted            bool              `json:"mod_activation_attempted"`
	CloudCallsMade                    bool              `json:"cloud_calls_made"`
	Problems                          []string          `json:"problems,omitempty"`
}

type permanentJournal struct {
	SchemaVersion string `json:"schema_version"`
	TransactionID string `json:"transaction_id"`
	ModName       string `json:"mod_name"`
	ModsRoot      string `json:"mods_root"`
	StagePath     string `json:"stage_path"`
	FinalPath     string `json:"final_path"`
	State         string `json:"state"`
}

func PermanentTransactionID(prep Prepared, mo2Root, modName string) string {
	return strings.ToLower(hashx.String(strings.ToUpper(prep.IdentityBefore.SHA256) + "|" + strings.ToLower(mo2Root) + "|" + strings.ToLower(modName) + "|v440rc7-permanent")[:12])
}

func PermanentRecoveryJournalPath(baseDir, txid string) string {
	return filepath.Join(baseDir, txid+".json")
}

func RunPermanentInstallTransaction(version string, prep Prepared, current TargetPreflightReport, pre PermanentCandidatePreflightReport, recoveryJournal string, fp PermanentFailurePoint, cleanupOnSuccess bool) (PermanentInstallReport, error) {
	r := PermanentInstallReport{
		SchemaVersion: "modops.v440-permanent-install-transaction.v1", Version: version, GeneratedAt: time.Now().UTC(), Scenario: string(fp), ExpectedSuccess: fp == PermanentFailNone,
		ModName: pre.ModName, Archive: prep.IdentityBefore, InstallPlan: prep.Plan, CleanupRequested: cleanupOnSuccess,
		RealMO2WriteScope: "DISABLED_MOD_DIRECTORY_ONLY", FormalProfileWriteAttempted: false, ModActivationAttempted: false, CloudCallsMade: false,
	}
	if !pre.Passed {
		return r, errors.New("permanent preflight is not PASS")
	}
	if !sameCoreTargetIdentity(current, TargetPreflightReport{MO2Root: pre.MO2Root, ProfileRoot: pre.ProfileRoot, ModsRoot: pre.ModsRoot, OverwriteRoot: pre.OverwriteRoot, ProfileName: pre.ProfileName, ModOrganizerExe: pre.ModOrganizerExe, ModOrganizerIni: pre.ModOrganizerIni, FormalProfileSnapshot: TreeSnapshot{Digest: pre.BeforeFormalProfileSHA256}, OverwriteSnapshot: TreeSnapshot{Digest: pre.BeforeOverwriteSHA256}}) {
		return r, errors.New("current target does not match preflight core identity")
	}
	if !SameContentIdentity(prep.IdentityBefore, pre.Archive) || !SameInstallPlan(prep.Plan, pre.InstallPlan) {
		return r, errors.New("archive or install plan changed since preflight")
	}
	proc := permanentProcessInventory()
	if !proc.Evaluated {
		return r, errors.New("Windows process inventory unavailable")
	}
	r.BlockedProcessesBefore = append([]string(nil), proc.ActiveBlocked...)
	if len(r.BlockedProcessesBefore) != 0 {
		return r, errors.New("blocked process active")
	}

	r.TransactionID = PermanentTransactionID(prep, pre.MO2Root, pre.ModName)
	r.StagePath = filepath.Join(pre.ModsRoot, PermanentStagePrefix+r.TransactionID)
	r.FinalPath = filepath.Join(pre.ModsRoot, pre.ModName)
	r.RecoveryJournal = recoveryJournal
	if recoveryJournal == "" {
		return r, errors.New("recovery journal path is required")
	}
	if !pathAbsent(r.StagePath) || !pathAbsent(r.FinalPath) {
		return r, errors.New("stage or final MOD path already exists")
	}

	beforeProfile, err := SnapshotTree(pre.ProfileRoot)
	if err != nil {
		return r, err
	}
	beforeOverwrite, err := SnapshotTree(pre.OverwriteRoot)
	if err != nil {
		return r, err
	}
	beforeMods, err := snapshotTopLevel(pre.ModsRoot)
	if err != nil {
		return r, err
	}
	r.BeforeFormalProfileSHA256 = beforeProfile.Digest
	r.BeforeOverwriteSHA256 = beforeOverwrite.Digest
	r.BeforeModsTopLevel = beforeMods
	if beforeProfile.Digest != pre.BeforeFormalProfileSHA256 || beforeOverwrite.Digest != pre.BeforeOverwriteSHA256 || beforeMods.Digest != pre.BeforeModsTopLevelSHA256 {
		return r, errors.New("target changed after permanent preflight")
	}

	allowed, err := permanentTransactionAllowed(pre.MO2Root, r.StagePath, r.FinalPath, prep.Plan)
	if err != nil {
		return r, err
	}
	r.AllowedMO2Writes = allowed
	rec := newRecorder(pre.MO2Root, allowed)
	j := permanentJournal{SchemaVersion: "modops.v440-permanent-recovery-journal.v2", TransactionID: r.TransactionID, ModName: r.ModName, ModsRoot: pre.ModsRoot, StagePath: r.StagePath, FinalPath: r.FinalPath, State: "PREPARED"}
	if err := writePermanentJournal(recoveryJournal, j); err != nil {
		return r, err
	}

	ownerData := permanentOwnerBytes(r.TransactionID, "PERMANENT_MOD")
	receiptData, receiptErr := permanentReceiptBytes(version, r.TransactionID, r.ModName, prep)
	if receiptErr != nil {
		return r, receiptErr
	}
	injected := func(point PermanentFailurePoint) error {
		if fp == point {
			r.InjectedFailure = true
			return fmt.Errorf("injected permanent install failure: %s", point)
		}
		return nil
	}
	half := (len(prep.Plan.Entries) + 1) / 2
	runErr := func() error {
		r.RealMO2WriteAttempted = true
		r.PermanentModInstallAttempted = true
		if err := rec.mkdir(r.StagePath); err != nil {
			return err
		}
		if err := rec.create(filepath.Join(r.StagePath, PermanentOwnerMarkerName), ownerData); err != nil {
			return err
		}
		if err := injected(PermanentFailAfterStageDir); err != nil {
			return err
		}
		for i, e := range prep.Plan.Entries {
			data, err := readBounded(filepath.Join(prep.StagingRoot, filepath.FromSlash(e.ArchivePath)), e.SizeBytes)
			if err != nil {
				return err
			}
			if err := rec.create(filepath.Join(r.StagePath, filepath.FromSlash(e.TargetPath)), data); err != nil {
				return err
			}
			if i == 0 {
				if err := injected(PermanentFailAfterFirstFile); err != nil {
					return err
				}
			}
			if i+1 == half {
				if err := injected(PermanentFailHalfway); err != nil {
					return err
				}
			}
		}
		if err := rec.create(filepath.Join(r.StagePath, PermanentInstallReceiptName), receiptData); err != nil {
			return err
		}
		if err := injected(PermanentFailAfterStaging); err != nil {
			return err
		}
		if err := validatePermanentTree(prep, r.StagePath, r.TransactionID, r.ModName); err != nil {
			return err
		}
		if err := rec.mark(r.FinalPath); err != nil {
			return err
		}
		if err := os.Rename(r.StagePath, r.FinalPath); err != nil {
			return err
		}
		r.CommitObserved = true
		j.State = "COMMITTED"
		if err := replacePermanentJournal(recoveryJournal, j); err != nil {
			return err
		}
		if err := injected(PermanentFailAfterCommit); err != nil {
			return err
		}
		if fp == PermanentFailValidation {
			r.InjectedFailure = true
			return errors.New("injected post-commit validation failure")
		}
		if err := validatePermanentTree(prep, r.FinalPath, r.TransactionID, r.ModName); err != nil {
			return err
		}
		r.FinalTreeValidated = true
		if fp == PermanentFailProcessInterrupt {
			r.InjectedFailure = true
			r.RecoveryUsed = true
			return errors.New("simulated process interruption after commit")
		}
		return nil
	}()
	r.ObservedMO2Writes = sortedKeys(rec.observed)
	r.MO2WriteSetWithinAllowed = rec.withinAllowed()

	afterCommit, commitSnapErr := snapshotTopLevel(pre.ModsRoot)
	if commitSnapErr == nil {
		r.AfterCommitModsTopLevel = afterCommit
		r.ModsInventoryExpectedAfterCommit = topLevelAddedExactly(beforeMods, afterCommit, r.ModName)
	}

	needRollback := fp != PermanentFailNone || runErr != nil || cleanupOnSuccess
	rollbackErr := error(nil)
	if needRollback {
		if fp == PermanentFailProcessInterrupt {
			rollbackErr = recoverPermanentOwned(recoveryJournal, pre.ModsRoot)
		} else if fp == PermanentFailRollbackInterrupt {
			r.InjectedFailure = true
			r.RecoveryUsed = true
			_ = removeOwned(r.FinalPath, r.TransactionID, "PERMANENT_MOD")
			rollbackErr = recoverPermanentOwned(recoveryJournal, pre.ModsRoot)
		} else {
			rollbackErr = rollbackPermanentOwned(r.TransactionID, r.StagePath, r.FinalPath, recoveryJournal)
		}
		if rollbackErr == nil {
			r.CleanupSucceeded = true
		}
	} else if runErr == nil {
		if err := os.Remove(recoveryJournal); err != nil && !os.IsNotExist(err) {
			rollbackErr = err
		}
		cleanupRecoveryDir(filepath.Dir(recoveryJournal))
	}
	if runErr != nil {
		r.Problems = append(r.Problems, "transaction: "+runErr.Error())
	}
	if rollbackErr != nil {
		r.Problems = append(r.Problems, "rollback/recovery: "+rollbackErr.Error())
	}

	afterProfile, apErr := SnapshotTree(pre.ProfileRoot)
	afterOverwrite, aoErr := SnapshotTree(pre.OverwriteRoot)
	afterMods, amErr := snapshotTopLevel(pre.ModsRoot)
	if apErr == nil {
		r.AfterFormalProfileSHA256 = afterProfile.Digest
	}
	if aoErr == nil {
		r.AfterOverwriteSHA256 = afterOverwrite.Digest
	}
	if amErr == nil {
		r.AfterFinalModsTopLevel = afterMods
	}
	r.ProtectedReadOnlyUnchanged = apErr == nil && aoErr == nil && beforeProfile.Digest == afterProfile.Digest && beforeOverwrite.Digest == afterOverwrite.Digest
	if needRollback {
		r.ModsInventoryRestoredAfterCleanup = amErr == nil && beforeMods.Digest == afterMods.Digest
	}
	curArchive, idErr := CaptureIdentity(prep.IdentityBefore.Path)
	r.SourceIdentityStable = idErr == nil && sameIdentity(prep.IdentityBefore, curArchive)
	endProc := permanentProcessInventory()
	if endProc.Evaluated {
		r.BlockedProcessesAfter = append([]string(nil), endProc.ActiveBlocked...)
	}
	_, jerr := os.Lstat(recoveryJournal)
	r.RecoveryJournalRemoved = os.IsNotExist(jerr)

	if fp == PermanentFailNone && runErr == nil && rollbackErr == nil && r.CommitObserved && r.FinalTreeValidated && r.MO2WriteSetWithinAllowed && r.SourceIdentityStable && r.ProtectedReadOnlyUnchanged && endProc.Evaluated && len(r.BlockedProcessesAfter) == 0 {
		if cleanupOnSuccess {
			if r.CleanupSucceeded && r.ModsInventoryRestoredAfterCleanup && r.RecoveryJournalRemoved {
				r.Passed = true
				r.InstallResult = "PASS_COMMITTED_VERIFIED_CLEANED"
				return r, nil
			}
		} else if pathExistsOwned(r.FinalPath, r.TransactionID, "PERMANENT_MOD") && r.ModsInventoryExpectedAfterCommit && r.RecoveryJournalRemoved {
			r.Passed = true
			r.InstallResult = "PASS_COMMITTED_DISABLED"
			return r, nil
		}
	}
	if fp != PermanentFailNone && (runErr != nil || fp == PermanentFailRollbackInterrupt) && rollbackErr == nil && r.CleanupSucceeded && r.ModsInventoryRestoredAfterCleanup && r.RecoveryJournalRemoved && r.MO2WriteSetWithinAllowed && r.SourceIdentityStable && r.ProtectedReadOnlyUnchanged && endProc.Evaluated && len(r.BlockedProcessesAfter) == 0 {
		r.Passed = true
		r.InstallResult = "EXPECTED_FAILURE_ROLLED_BACK"
		return r, nil
	}
	if r.InstallResult == "" {
		r.InstallResult = "FAIL_CONTRACT"
	}
	return r, errors.New("permanent install transaction contract failed")
}

func permanentTransactionAllowed(mo2Root, stage, final string, plan Plan) ([]string, error) {
	set := map[string]bool{}
	add := func(abs string) error {
		if !pathWithin(mo2Root, abs) {
			return fmt.Errorf("write escapes MO2 root: %s", abs)
		}
		rel, err := filepath.Rel(mo2Root, abs)
		if err != nil {
			return err
		}
		set[filepath.ToSlash(rel)] = true
		return nil
	}
	addParents := func(abs, boundary string) error {
		if err := add(abs); err != nil {
			return err
		}
		cur := filepath.Dir(abs)
		for !samePath(cur, boundary) && pathWithin(boundary, cur) {
			if err := add(cur); err != nil {
				return err
			}
			cur = filepath.Dir(cur)
		}
		return nil
	}
	if err := add(stage); err != nil {
		return nil, err
	}
	if err := add(filepath.Join(stage, PermanentOwnerMarkerName)); err != nil {
		return nil, err
	}
	if err := add(filepath.Join(stage, PermanentInstallReceiptName)); err != nil {
		return nil, err
	}
	for _, e := range plan.Entries {
		if err := addParents(filepath.Join(stage, filepath.FromSlash(e.TargetPath)), stage); err != nil {
			return nil, err
		}
	}
	if err := add(final); err != nil {
		return nil, err
	}
	return sortedKeys(set), nil
}

type PermanentReceiptFile struct {
	Path      string `json:"path"`
	SizeBytes int64  `json:"size_bytes"`
	SHA256    string `json:"sha256"`
}

type PermanentInstallReceipt struct {
	SchemaVersion     string                 `json:"schema_version"`
	Version           string                 `json:"version"`
	TransactionID     string                 `json:"transaction_id"`
	ModName           string                 `json:"mod_name"`
	ArchiveFilename   string                 `json:"archive_filename"`
	ArchiveSizeBytes  int64                  `json:"archive_size_bytes"`
	ArchiveSHA256     string                 `json:"archive_sha256"`
	InstallPlanSHA256 string                 `json:"install_plan_sha256"`
	ActivationState   string                 `json:"activation_state"`
	Files             []PermanentReceiptFile `json:"files"`
}

func permanentOwnerBytes(txid, kind string) []byte {
	b, _ := json.Marshal(map[string]any{"schema_version": "modops.owner.v1", "transaction_id": txid, "artifact_kind": kind})
	return append(b, '\n')
}
func permanentReceiptBytes(version, txid, modName string, prep Prepared) ([]byte, error) {
	planRaw, err := json.Marshal(prep.Plan)
	if err != nil {
		return nil, err
	}
	receipt := PermanentInstallReceipt{
		SchemaVersion: "modops.v440-permanent-install-receipt.v1", Version: version, TransactionID: txid, ModName: modName,
		ArchiveFilename: prep.IdentityBefore.Filename, ArchiveSizeBytes: prep.IdentityBefore.SizeBytes, ArchiveSHA256: strings.ToUpper(prep.IdentityBefore.SHA256),
		InstallPlanSHA256: strings.ToUpper(hashx.Bytes(planRaw)), ActivationState: "DISABLED_NOT_IN_FORMAL_MODLIST",
	}
	for _, e := range prep.Plan.Entries {
		p := filepath.Join(prep.StagingRoot, filepath.FromSlash(e.ArchivePath))
		h, err := hashx.File(p)
		if err != nil {
			return nil, err
		}
		receipt.Files = append(receipt.Files, PermanentReceiptFile{Path: e.TargetPath, SizeBytes: e.SizeBytes, SHA256: strings.ToUpper(h)})
	}
	sort.Slice(receipt.Files, func(i, j int) bool { return receipt.Files[i].Path < receipt.Files[j].Path })
	b, err := json.MarshalIndent(receipt, "", "  ")
	if err != nil {
		return nil, err
	}
	return append(b, '\n'), nil
}

func validatePermanentTree(prep Prepared, root, txid, modName string) error {
	if !pathExistsOwned(root, txid, "PERMANENT_MOD") {
		return errors.New("permanent owner marker missing/mismatched")
	}
	raw, err := os.ReadFile(filepath.Join(root, PermanentInstallReceiptName))
	if err != nil {
		return err
	}
	var rec PermanentInstallReceipt
	if err := json.Unmarshal(raw, &rec); err != nil {
		return err
	}
	if rec.SchemaVersion != "modops.v440-permanent-install-receipt.v1" || rec.TransactionID != txid || rec.ModName != modName || rec.ActivationState != "DISABLED_NOT_IN_FORMAL_MODLIST" || !strings.EqualFold(rec.ArchiveSHA256, prep.IdentityBefore.SHA256) {
		return errors.New("permanent install receipt mismatch")
	}
	if len(rec.Files) != len(prep.Plan.Entries) {
		return errors.New("permanent receipt payload count mismatch")
	}
	expected := map[string]PermanentReceiptFile{}
	for _, f := range rec.Files {
		expected[f.Path] = f
	}
	for _, e := range prep.Plan.Entries {
		rf, ok := expected[e.TargetPath]
		if !ok || rf.SizeBytes != e.SizeBytes {
			return fmt.Errorf("receipt entry mismatch: %s", e.TargetPath)
		}
		dst := filepath.Join(root, filepath.FromSlash(e.TargetPath))
		_, info, err := filex.RequireRegular(dst)
		if err != nil {
			return err
		}
		if info.Size() != e.SizeBytes {
			return fmt.Errorf("permanent payload size mismatch: %s", e.TargetPath)
		}
		hd, err := hashx.File(dst)
		if err != nil {
			return err
		}
		if !strings.EqualFold(hd, rf.SHA256) {
			return fmt.Errorf("permanent payload hash mismatch: %s", e.TargetPath)
		}
	}
	files, err := filex.WalkRegularFiles(root)
	if err != nil {
		return err
	}
	allowed := map[string]bool{PermanentOwnerMarkerName: true, PermanentInstallReceiptName: true}
	for _, e := range prep.Plan.Entries {
		allowed[e.TargetPath] = true
	}
	for _, rel := range files {
		if !allowed[rel] {
			return fmt.Errorf("unexpected file in permanent MOD tree: %s", rel)
		}
	}
	if len(files) != len(allowed) {
		return errors.New("permanent MOD tree is missing expected files")
	}
	return nil
}

func validateOwnedPermanentTreeFromReceipt(root, txid, modName string) error {
	if !pathExistsOwned(root, txid, "PERMANENT_MOD") {
		return errors.New("permanent owner marker missing/mismatched")
	}
	raw, err := os.ReadFile(filepath.Join(root, PermanentInstallReceiptName))
	if err != nil {
		return err
	}
	var rec PermanentInstallReceipt
	if err := json.Unmarshal(raw, &rec); err != nil {
		return err
	}
	if rec.SchemaVersion != "modops.v440-permanent-install-receipt.v1" || rec.TransactionID != txid || rec.ModName != modName || rec.ActivationState != "DISABLED_NOT_IN_FORMAL_MODLIST" {
		return errors.New("permanent install receipt mismatch")
	}
	allowed := map[string]bool{PermanentOwnerMarkerName: true, PermanentInstallReceiptName: true}
	for _, f := range rec.Files {
		clean, err := filex.ValidatePortableRelative(f.Path)
		if err != nil {
			return err
		}
		allowed[clean] = true
		abs := filepath.Join(root, filepath.FromSlash(clean))
		_, info, err := filex.RequireRegular(abs)
		if err != nil {
			return err
		}
		if info.Size() != f.SizeBytes {
			return fmt.Errorf("installed MOD drifted in size: %s", clean)
		}
		h, err := hashx.File(abs)
		if err != nil {
			return err
		}
		if !strings.EqualFold(h, f.SHA256) {
			return fmt.Errorf("installed MOD drifted in hash: %s", clean)
		}
	}
	files, err := filex.WalkRegularFiles(root)
	if err != nil {
		return err
	}
	for _, rel := range files {
		if !allowed[rel] {
			return fmt.Errorf("installed MOD contains untracked file: %s", rel)
		}
	}
	if len(files) != len(allowed) {
		return errors.New("installed MOD tree is missing tracked files")
	}
	return nil
}

func pathExistsOwned(root, txid, kind string) bool {
	if _, err := os.Lstat(root); err != nil {
		return false
	}
	data, err := os.ReadFile(filepath.Join(root, PermanentOwnerMarkerName))
	if err != nil {
		return false
	}
	var o map[string]any
	if json.Unmarshal(data, &o) != nil {
		return false
	}
	return o["transaction_id"] == txid && o["artifact_kind"] == kind
}

func writePermanentJournal(path string, j permanentJournal) error {
	if err := filex.EnsureNoSymlinkComponents(filepath.Dir(path)); err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	if _, err := os.Lstat(path); !os.IsNotExist(err) {
		if err == nil {
			return errors.New("recovery journal already exists")
		}
		return err
	}
	data, _ := json.MarshalIndent(j, "", "  ")
	f, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	if _, err = f.Write(append(data, '\n')); err != nil {
		f.Close()
		return err
	}
	if err = f.Sync(); err != nil {
		f.Close()
		return err
	}
	return f.Close()
}
func replacePermanentJournal(path string, j permanentJournal) error {
	return atomicx.WriteJSON(path, j)
}
func rollbackPermanentOwned(txid, stage, final, journal string) error {
	if err := removeOwned(final, txid, "PERMANENT_MOD"); err != nil {
		return err
	}
	if err := removeOwned(stage, txid, "PERMANENT_MOD"); err != nil {
		return err
	}
	if err := os.Remove(journal); err != nil && !os.IsNotExist(err) {
		return err
	}
	cleanupRecoveryDir(filepath.Dir(journal))
	return nil
}
func RecoverPermanentJournal(journal, expectedModsRoot string) error {
	return recoverPermanentOwned(journal, expectedModsRoot)
}

func RollbackCommittedPermanentMod(report PermanentInstallReport) error {
	if !report.CommitObserved || report.TransactionID == "" || report.FinalPath == "" {
		return errors.New("report does not describe a committed permanent MOD")
	}
	if err := removeOwned(report.FinalPath, report.TransactionID, "PERMANENT_MOD"); err != nil {
		return err
	}
	if report.RecoveryJournal != "" {
		_ = os.Remove(report.RecoveryJournal)
		cleanupRecoveryDir(filepath.Dir(report.RecoveryJournal))
	}
	return nil
}

func recoverPermanentOwned(journal, expectedModsRoot string) error {
	raw, err := os.ReadFile(journal)
	if err != nil {
		if os.IsNotExist(err) {
			return nil
		}
		return err
	}
	var j permanentJournal
	if err := json.Unmarshal(raw, &j); err != nil {
		return err
	}
	if j.SchemaVersion != "modops.v440-permanent-recovery-journal.v2" || !validPermanentTransactionID(j.TransactionID) {
		return errors.New("invalid permanent recovery journal")
	}
	if strings.TrimSpace(expectedModsRoot) == "" || strings.TrimSpace(j.ModsRoot) == "" {
		return errors.New("permanent recovery journal missing canonical mods root")
	}
	expectedAbs, err := filepath.Abs(expectedModsRoot)
	if err != nil {
		return err
	}
	journalAbs, err := filepath.Abs(j.ModsRoot)
	if err != nil {
		return err
	}
	if !samePath(expectedAbs, journalAbs) {
		return errors.New("permanent recovery journal mods root does not match accepted canonical mods root")
	}
	qualification := strings.HasPrefix(strings.ToLower(strings.TrimSpace(j.ModName)), strings.ToLower(PermanentQualificationPrefix))
	cleanName, err := validatePermanentModName(j.ModName, qualification)
	if err != nil {
		return fmt.Errorf("permanent recovery journal MOD name: %w", err)
	}
	expectedStage := filepath.Join(expectedAbs, PermanentStagePrefix+j.TransactionID)
	expectedFinal := filepath.Join(expectedAbs, cleanName)
	if !samePath(j.StagePath, expectedStage) || !samePath(j.FinalPath, expectedFinal) {
		return errors.New("permanent recovery journal paths do not match canonical transaction paths")
	}
	if !pathWithin(expectedAbs, j.StagePath) || !pathWithin(expectedAbs, j.FinalPath) || samePath(expectedAbs, j.StagePath) || samePath(expectedAbs, j.FinalPath) {
		return errors.New("permanent recovery journal paths escape or equal canonical mods root")
	}
	if err := filex.EnsureNoSymlinkComponents(expectedAbs); err != nil {
		return fmt.Errorf("canonical mods root safety: %w", err)
	}
	return rollbackPermanentOwned(j.TransactionID, expectedStage, expectedFinal, journal)
}

func validPermanentTransactionID(txid string) bool {
	if len(txid) != 12 {
		return false
	}
	for _, r := range txid {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f')) {
			return false
		}
	}
	return true
}

func topLevelAddedExactly(before, after TopLevelInventory, name string) bool {
	if len(after.Entries) != len(before.Entries)+1 {
		return false
	}
	b := map[string]TopLevelEntry{}
	for _, e := range before.Entries {
		b[strings.ToLower(e.Name)] = e
	}
	added := 0
	for _, e := range after.Entries {
		k := strings.ToLower(e.Name)
		if old, ok := b[k]; ok {
			if old != e {
				return false
			}
			delete(b, k)
			continue
		}
		if strings.EqualFold(e.Name, name) && e.Kind == "DIRECTORY" {
			added++
			continue
		}
		return false
	}
	return len(b) == 0 && added == 1
}

func topLevelRemovedExactly(before, after TopLevelInventory, name string) bool {
	if len(after.Entries)+1 != len(before.Entries) {
		return false
	}
	a := map[string]TopLevelEntry{}
	for _, e := range after.Entries {
		a[strings.ToLower(e.Name)] = e
	}
	removed := 0
	for _, e := range before.Entries {
		k := strings.ToLower(e.Name)
		if now, ok := a[k]; ok {
			if now != e {
				return false
			}
			delete(a, k)
			continue
		}
		if strings.EqualFold(e.Name, name) && e.Kind == "DIRECTORY" {
			removed++
			continue
		}
		return false
	}
	return len(a) == 0 && removed == 1
}

func RunPermanentInstallFailureMatrix(version string, prep Prepared, current TargetPreflightReport, pre PermanentCandidatePreflightReport, journalDir string) ([]PermanentInstallReport, error) {
	points := PermanentFailurePoints()
	reports := make([]PermanentInstallReport, 0, len(points))
	for i, p := range points {
		jp := filepath.Join(journalDir, fmt.Sprintf("%02d-%s.json", i+1, strings.ToLower(string(p))))
		r, err := RunPermanentInstallTransaction(version, prep, current, pre, jp, p, false)
		reports = append(reports, r)
		if err != nil {
			return reports, fmt.Errorf("permanent failure scenario %s: %w", p, err)
		}
	}
	return reports, nil
}

func AllPermanentFailureMatrixPassed(reports []PermanentInstallReport) bool {
	if len(reports) != 8 {
		return false
	}
	rec := 0
	for _, r := range reports {
		if !r.Passed || r.InstallResult != "EXPECTED_FAILURE_ROLLED_BACK" || !r.ModsInventoryRestoredAfterCleanup || !r.ProtectedReadOnlyUnchanged {
			return false
		}
		if r.RecoveryUsed {
			rec++
		}
	}
	return rec == 2
}

type PermanentQualificationReport struct {
	SchemaVersion               string                            `json:"schema_version"`
	Version                     string                            `json:"version"`
	GeneratedAt                 time.Time                         `json:"generated_at"`
	Passed                      bool                              `json:"passed"`
	PackageExecutableSHA256     string                            `json:"package_executable_sha256"`
	PackageManifestSHA256       string                            `json:"package_manifest_sha256"`
	Preflight                   PermanentCandidatePreflightReport `json:"preflight"`
	CommitCleanup               PermanentInstallReport            `json:"commit_cleanup"`
	FailureScenarios            []PermanentInstallReport          `json:"failure_scenarios"`
	FailureScenarioCount        int                               `json:"failure_scenario_count"`
	FailureScenariosPassed      int                               `json:"failure_scenarios_passed"`
	RecoveryUsedScenarios       int                               `json:"recovery_used_scenarios"`
	FormalProfileWriteAttempted bool                              `json:"formal_profile_write_attempted"`
	ModActivationAttempted      bool                              `json:"mod_activation_attempted"`
	ProductionCommandQualified  bool                              `json:"production_command_qualified"`
}

func BuildPermanentQualificationReport(version, exeSHA, manifestSHA string, pre PermanentCandidatePreflightReport, commit PermanentInstallReport, failures []PermanentInstallReport) PermanentQualificationReport {
	q := PermanentQualificationReport{SchemaVersion: "modops.v440-permanent-install-qualification.v1", Version: version, GeneratedAt: time.Now().UTC(), PackageExecutableSHA256: strings.ToUpper(exeSHA), PackageManifestSHA256: strings.ToUpper(manifestSHA), Preflight: pre, CommitCleanup: commit, FailureScenarios: failures, FailureScenarioCount: len(failures)}
	for _, r := range failures {
		if r.Passed && r.InstallResult == "EXPECTED_FAILURE_ROLLED_BACK" {
			q.FailureScenariosPassed++
		}
		if r.RecoveryUsed {
			q.RecoveryUsedScenarios++
		}
	}
	q.Passed = pre.Passed && commit.Passed && commit.InstallResult == "PASS_COMMITTED_VERIFIED_CLEANED" && AllPermanentFailureMatrixPassed(failures) && q.RecoveryUsedScenarios == 2
	q.ProductionCommandQualified = q.Passed
	return q
}

func PermanentQualificationMarkdown(q PermanentQualificationReport) string {
	var b strings.Builder
	fmt.Fprintf(&b, "# v4.4.0 RC7 Permanent MOD Install Qualification\n\n- Passed: `%t`\n- Commit/Cleanup: `%s`\n- Failure Injection: `%d/%d`\n- Recovery used: `%d`\n- Production command qualified: `%t`\n- Formal Profile write attempted: `false`\n- Mod activation attempted: `false`\n", q.Passed, q.CommitCleanup.InstallResult, q.FailureScenariosPassed, q.FailureScenarioCount, q.RecoveryUsedScenarios, q.ProductionCommandQualified)
	return b.String()
}

type PermanentUninstallReport struct {
	SchemaVersion                     string            `json:"schema_version"`
	Version                           string            `json:"version"`
	GeneratedAt                       time.Time         `json:"generated_at"`
	Passed                            bool              `json:"passed"`
	ModName                           string            `json:"mod_name"`
	ModPath                           string            `json:"mod_path"`
	TransactionID                     string            `json:"transaction_id"`
	FormalModlistEntryAbsent          bool              `json:"formal_modlist_entry_absent"`
	TreeOwnedByModOps                 bool              `json:"tree_owned_by_modops"`
	ProtectedReadOnlyUnchanged        bool              `json:"protected_readonly_unchanged"`
	BeforeModsTopLevel                TopLevelInventory `json:"before_mods_top_level"`
	AfterModsTopLevel                 TopLevelInventory `json:"after_mods_top_level"`
	ModsInventoryExpectedAfterRemoval bool              `json:"mods_inventory_expected_after_removal"`
	ModRemoved                        bool              `json:"mod_removed"`
	RealMO2WriteAttempted             bool              `json:"real_mo2_write_attempted"`
	FormalProfileWriteAttempted       bool              `json:"formal_profile_write_attempted"`
	ModActivationAttempted            bool              `json:"mod_activation_attempted"`
	CloudCallsMade                    bool              `json:"cloud_calls_made"`
	Problems                          []string          `json:"problems,omitempty"`
}

func RunPermanentUninstall(version string, current TargetPreflightReport, modName string) (PermanentUninstallReport, error) {
	r := PermanentUninstallReport{SchemaVersion: "modops.v440-permanent-uninstall.v1", Version: version, GeneratedAt: time.Now().UTC(), ModName: modName, ModPath: filepath.Join(current.ModsRoot, modName), FormalProfileWriteAttempted: false, ModActivationAttempted: false, CloudCallsMade: false}
	clean, err := validatePermanentModName(modName, false)
	if err != nil {
		return r, err
	}
	r.ModName = clean
	r.ModPath = filepath.Join(current.ModsRoot, clean)
	proc := permanentProcessInventory()
	if !proc.Evaluated || len(proc.ActiveBlocked) != 0 {
		return r, errors.New("blocked process active or inventory unavailable")
	}
	modlist, err := os.ReadFile(filepath.Join(current.ProfileRoot, "modlist.txt"))
	if err != nil {
		return r, err
	}
	r.FormalModlistEntryAbsent = !modlistMentionsCandidate(modlist, clean)
	if !r.FormalModlistEntryAbsent {
		return r, errors.New("refusing uninstall while formal modlist references MOD")
	}
	owner, err := os.ReadFile(filepath.Join(r.ModPath, PermanentOwnerMarkerName))
	if err != nil {
		return r, err
	}
	var o map[string]any
	if json.Unmarshal(owner, &o) != nil {
		return r, errors.New("invalid owner marker")
	}
	txid, _ := o["transaction_id"].(string)
	kind, _ := o["artifact_kind"].(string)
	if txid == "" || kind != "PERMANENT_MOD" {
		return r, errors.New("MOD is not owned by ModOps permanent installer")
	}
	r.TransactionID = txid
	r.TreeOwnedByModOps = true
	if err := validateOwnedPermanentTreeFromReceipt(r.ModPath, txid, clean); err != nil {
		return r, err
	}
	beforeP, err := SnapshotTree(current.ProfileRoot)
	if err != nil {
		return r, err
	}
	beforeO, err := SnapshotTree(current.OverwriteRoot)
	if err != nil {
		return r, err
	}
	beforeMods, err := snapshotTopLevel(current.ModsRoot)
	if err != nil {
		return r, err
	}
	r.BeforeModsTopLevel = beforeMods
	r.RealMO2WriteAttempted = true
	if err := removeOwned(r.ModPath, txid, "PERMANENT_MOD"); err != nil {
		return r, err
	}
	_, statErr := os.Lstat(r.ModPath)
	r.ModRemoved = os.IsNotExist(statErr)
	afterP, err := SnapshotTree(current.ProfileRoot)
	if err != nil {
		return r, err
	}
	afterO, err := SnapshotTree(current.OverwriteRoot)
	if err != nil {
		return r, err
	}
	afterMods, err := snapshotTopLevel(current.ModsRoot)
	if err != nil {
		return r, err
	}
	r.AfterModsTopLevel = afterMods
	r.ModsInventoryExpectedAfterRemoval = topLevelRemovedExactly(beforeMods, afterMods, clean)
	r.ProtectedReadOnlyUnchanged = beforeP.Digest == afterP.Digest && beforeO.Digest == afterO.Digest
	r.Passed = r.ModRemoved && r.ProtectedReadOnlyUnchanged && r.ModsInventoryExpectedAfterRemoval
	if !r.Passed {
		return r, errors.New("permanent uninstall contract failed")
	}
	return r, nil
}

func sortStringsCaseFold(in []string) {
	sort.Slice(in, func(i, j int) bool { return strings.ToLower(in[i]) < strings.ToLower(in[j]) })
}
