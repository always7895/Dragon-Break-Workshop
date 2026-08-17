package activation

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path"
	"path/filepath"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modarchive"
)

type FormalActivationCanaryPolicy struct {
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
	MandatoryRollback                              bool `json:"mandatory_rollback"`
	CandidateRepositoryCanaryInstallAuthorized     bool `json:"candidate_repository_canary_install_authorized"`
	FormalCanaryProfileWriteAuthorized             bool `json:"formal_canary_profile_write_authorized"`
	ProductionCandidateRepositoryInstallAuthorized bool `json:"production_candidate_repository_install_authorized"`
	ProductionFormalProfileWriteAuthorized         bool `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized              bool `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized                    bool `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized                       bool `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                           bool `json:"cloud_calls_authorized"`
}

type FormalActivationCanaryReport struct {
	SchemaVersion                          string                           `json:"schema_version"`
	Version                                string                           `json:"version"`
	GeneratedAt                            time.Time                        `json:"generated_at"`
	Passed                                 bool                             `json:"passed"`
	Phase                                  string                           `json:"phase"`
	TransactionID                          string                           `json:"transaction_id"`
	RC6AcceptanceParentLocked              bool                             `json:"rc6_acceptance_parent_locked"`
	RC6AcceptanceEvidenceSHA256            string                           `json:"rc6_acceptance_evidence_sha256"`
	TargetPreflightLockMatched             bool                             `json:"target_preflight_lock_matched"`
	ArchiveContentLockMatched              bool                             `json:"archive_content_lock_matched"`
	InstallPlanLockMatched                 bool                             `json:"install_plan_lock_matched"`
	LootBridgeIdentityMatched              bool                             `json:"loot_bridge_identity_matched"`
	CandidateModName                       string                           `json:"candidate_mod_name"`
	CandidateModPath                       string                           `json:"candidate_mod_path"`
	FormalProfileRoot                      string                           `json:"formal_profile_root"`
	FormalModlistPath                      string                           `json:"formal_modlist_path"`
	FormalTempPath                         string                           `json:"formal_temp_path"`
	RecoveryJournalPath                    string                           `json:"recovery_journal_path"`
	BackupPath                             string                           `json:"backup_path"`
	CurrentModlistSHA256                   string                           `json:"current_modlist_sha256"`
	ProposedModlistSHA256                  string                           `json:"proposed_modlist_sha256"`
	ActiveModlistSHA256                    string                           `json:"active_modlist_sha256"`
	RestoredModlistSHA256                  string                           `json:"restored_modlist_sha256"`
	CandidateEntryCountDuringTransaction   int                              `json:"candidate_entry_count_during_transaction"`
	CandidateEnabledDuringTransaction      bool                             `json:"candidate_enabled_during_transaction"`
	ExistingEntriesPreservedDuringCanary   bool                             `json:"existing_entries_preserved_during_canary"`
	CandidatePayloadValidated              bool                             `json:"candidate_payload_validated"`
	PluginCandidateCount                   int                              `json:"plugin_candidate_count"`
	AssetConflictCount                     int                              `json:"asset_conflict_count"`
	AllowedMO2Writes                       []string                         `json:"allowed_mo2_writes"`
	ObservedMO2Writes                      []string                         `json:"observed_mo2_writes"`
	ExactMO2WriteSetMatch                  bool                             `json:"exact_mo2_write_set_match"`
	BeforeFormalProfileSHA256              string                           `json:"before_formal_profile_sha256"`
	AfterFormalProfileSHA256               string                           `json:"after_formal_profile_sha256"`
	BeforeOverwriteSHA256                  string                           `json:"before_overwrite_sha256"`
	AfterOverwriteSHA256                   string                           `json:"after_overwrite_sha256"`
	BeforeModsInventorySHA256              string                           `json:"before_mods_inventory_sha256"`
	AfterModsInventorySHA256               string                           `json:"after_mods_inventory_sha256"`
	FormalProfileUnchangedAfterRollback    bool                             `json:"formal_profile_unchanged_after_rollback"`
	OverwriteUnchanged                     bool                             `json:"overwrite_unchanged"`
	ModsInventoryUnchangedAfterRollback    bool                             `json:"mods_inventory_unchanged_after_rollback"`
	CandidateModRemoved                    bool                             `json:"candidate_mod_removed"`
	FormalTempRemoved                      bool                             `json:"formal_temp_removed"`
	RecoveryJournalRemoved                 bool                             `json:"recovery_journal_removed"`
	BackupRemoved                          bool                             `json:"backup_removed"`
	SourceArchiveIdentityStable            bool                             `json:"source_archive_identity_stable"`
	BlockedProcessesBefore                 []string                         `json:"blocked_processes_before"`
	BlockedProcessesAfter                  []string                         `json:"blocked_processes_after"`
	RealMO2WriteAttempted                  bool                             `json:"real_mo2_write_attempted"`
	RealMO2WriteScope                      string                           `json:"real_mo2_write_scope"`
	CandidateRepositoryWriteAttempted      bool                             `json:"candidate_repository_write_attempted"`
	FormalProfileWriteAttempted            bool                             `json:"formal_profile_write_attempted"`
	FormalProfileWriteScope                string                           `json:"formal_profile_write_scope"`
	ModActivationAttempted                 bool                             `json:"mod_activation_attempted"`
	ModActivationScope                     string                           `json:"mod_activation_scope"`
	ProductionCandidateInstallAuthorized   bool                             `json:"production_candidate_install_authorized"`
	ProductionFormalProfileWriteAuthorized bool                             `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool                             `json:"production_mod_activation_authorized"`
	LootCandidateSortExecuted              bool                             `json:"loot_candidate_sort_executed"`
	LoadOrderApplied                       bool                             `json:"load_order_applied"`
	CloudCallsMade                         bool                             `json:"cloud_calls_made"`
	Problems                               []string                         `json:"problems,omitempty"`
	CurrentTargetBefore                    modarchive.TargetPreflightReport `json:"current_target_before"`
	CurrentTargetAfter                     modarchive.TargetPreflightReport `json:"current_target_after"`
}

type formalRecoveryJournal struct {
	SchemaVersion         string `json:"schema_version"`
	Version               string `json:"version"`
	TransactionID         string `json:"transaction_id"`
	MO2Root               string `json:"mo2_root"`
	ModsRoot              string `json:"mods_root"`
	FormalProfileRoot     string `json:"formal_profile_root"`
	FormalModlistPath     string `json:"formal_modlist_path"`
	CandidateModName      string `json:"candidate_mod_name"`
	CandidateModPath      string `json:"candidate_mod_path"`
	FormalTempPath        string `json:"formal_temp_path"`
	BackupPath            string `json:"backup_path"`
	BeforeModlistSHA256   string `json:"before_modlist_sha256"`
	ProposedModlistSHA256 string `json:"proposed_modlist_sha256"`
	OwnerMarker           string `json:"owner_marker"`
}

func loadFormalActivationCanaryPolicy(root string) (FormalActivationCanaryPolicy, error) {
	var p FormalActivationCanaryPolicy
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-formal-activation-canary-policy.json"), 1<<20, &p, true); err != nil {
		return p, err
	}
	if p.SchemaVersion != "modops.v450-formal-activation-canary-policy.v1" || p.Phase != "FORMAL_PROFILE_ACTIVATION_CANARY_TRANSACTION" || p.CandidateOwnerMarker != ".modops-formal-activation-owner.json" || p.FormalTempPrefix != ".modops-formal-activation-" || p.RecoveryDirectoryName != "ModOps-v450-RC8-Formal-Activation-Recovery" || p.CanonicalModlistHeader != "# This file was automatically generated by Mod Organizer." || p.MaxWindowsPath != 239 {
		return p, errors.New("formal activation canary policy identity mismatch")
	}
	if !p.MandatoryRollback || !p.CandidateRepositoryCanaryInstallAuthorized || !p.FormalCanaryProfileWriteAuthorized || p.ProductionCandidateRepositoryInstallAuthorized || p.ProductionFormalProfileWriteAuthorized || p.ProductionModActivationAuthorized || p.LootCandidateSortAuthorized || p.LoadOrderApplyAuthorized || p.CloudCallsAuthorized {
		return p, errors.New("formal activation canary capability boundary mismatch")
	}
	if p.PackageLocalFixture.Filename != "synthetic-harmless-mod.zip" || p.PackageLocalFixture.RelativePath != "fixtures/v440/synthetic-harmless-mod.zip" || p.PackageLocalFixture.SizeBytes != 852 || !strings.EqualFold(p.PackageLocalFixture.SHA256, "C5B958481464A367086F3C958657D50517F9DC1F0A9464BA3D5F079BC7DB51AF") {
		return p, errors.New("formal activation canary fixture lock mismatch")
	}
	return p, nil
}

func loadFormalCanarySerializationLock(root string) (FormalSerializationLock, error) {
	var l FormalSerializationLock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-mo2-formal-activation-canary-serialization-lock.json"), 1<<20, &l, true); err != nil {
		return l, err
	}
	if l.SchemaVersion != "modops.v450-mo2-formal-activation-canary-serialization-lock.v1" || l.Repository != "ModOrganizer2/modorganizer" || l.CommitSHA != "4907704797c66b64aab98a8bc4643109e784633e" || l.SourcePath != "src/profile.cpp" || l.SourceBlobSHA != "4970f457f641021690e290dad07a3a081199d5d7" || l.WriterHeader != "# This file was automatically generated by Mod Organizer." || l.EnabledPrefix != "+" || l.DisabledPrefix != "-" || l.ForeignPrefix != "*" || l.NewRegularModPriorityContract != "NEW_REGULAR_MOD_NOT_IN_PROFILE_GETS_PRIORITY_ABOVE_KNOWN_REGULAR_MODS" || l.WriterOrderContract != "WRITE_REVERSE_PRIORITY_ORDER" || l.CandidateInsertionContract != "FIRST_STATUS_ENTRY_AFTER_CANONICAL_HEADER" || l.Policy != "FORMAL_CANARY_EXACT_BYTE_WRITE_MANDATORY_ROLLBACK_NO_PRODUCTION" {
		return l, errors.New("MO2 formal activation canary serialization lock mismatch")
	}
	return l, nil
}
func RunFormalActivationCanary(root string, accepted FormalActivationPreflightReport, rc6EvidenceSHA string) (r FormalActivationCanaryReport, runErr error) {
	p, err := loadFormalActivationCanaryPolicy(root)
	if err != nil {
		return r, err
	}
	if _, err := loadFormalCanarySerializationLock(root); err != nil {
		return r, err
	}
	r = FormalActivationCanaryReport{SchemaVersion: "modops.v450-formal-activation-canary.v1", Version: buildinfo.Version, GeneratedAt: time.Now().UTC(), Phase: p.Phase, RC6AcceptanceParentLocked: true, RC6AcceptanceEvidenceSHA256: strings.ToUpper(rc6EvidenceSHA), RealMO2WriteScope: "FORMAL_ACTIVATION_CANARY_CANDIDATE_REPOSITORY_AND_EXACT_MODLIST_ONLY", FormalProfileWriteScope: "FORMAL_PROFILE_MODLIST_ONLY_MANDATORY_ROLLBACK", ModActivationScope: "FORMAL_PROFILE_CANARY_ONLY_MANDATORY_ROLLBACK", ProductionCandidateInstallAuthorized: false, ProductionFormalProfileWriteAuthorized: false, ProductionModActivationAuthorized: false, LootCandidateSortExecuted: false, LoadOrderApplied: false, CloudCallsMade: false}
	if err := validateAcceptedFormalPreflight(accepted); err != nil {
		return r, err
	}
	r.CandidateModName = accepted.CandidateModName
	r.CandidateModPath = accepted.CandidateModPath
	r.FormalProfileRoot = accepted.ProfileRoot
	r.FormalModlistPath = filepath.Join(accepted.ProfileRoot, "modlist.txt")
	r.FormalTempPath = accepted.PlannedFormalTempPath
	r.CurrentModlistSHA256 = accepted.CurrentModlistSHA256
	r.ProposedModlistSHA256 = accepted.ProposedModlistSHA256
	txid := strings.ToLower(hashx.String(strings.ToUpper(rc6EvidenceSHA) + "|" + accepted.CandidateModName + "|" + accepted.ProposedModlistSHA256)[:12])
	r.TransactionID = txid
	recoveryRoot := filepath.Join(filepath.Dir(root), p.RecoveryDirectoryName)
	r.RecoveryJournalPath = filepath.Join(recoveryRoot, txid+".json")
	r.BackupPath = filepath.Join(recoveryRoot, txid+"-modlist.before.bin")
	if pathWithin(accepted.MO2Root, recoveryRoot) || !pathWithin(accepted.ModsRoot, accepted.CandidateModPath) || !pathWithin(accepted.ProfileRoot, r.FormalTempPath) {
		return r, errors.New("formal canary path binding violation")
	}
	for _, x := range []string{accepted.CandidateModPath, r.FormalTempPath, r.RecoveryJournalPath, r.BackupPath} {
		if len(x) > p.MaxWindowsPath {
			return r, fmt.Errorf("formal canary path exceeds bound: %s", x)
		}
	}

	stage, err := os.MkdirTemp("", "modops-v450-rc7-formal-canary-*")
	if err != nil {
		return r, err
	}
	defer os.RemoveAll(stage)
	fixture := filepath.Join(root, filepath.FromSlash(p.PackageLocalFixture.RelativePath))
	prep, err := modarchive.Prepare(fixture, filepath.Join(stage, "archive"))
	if err != nil {
		return r, err
	}
	r.ArchiveContentLockMatched = modarchive.SameContentIdentity(prep.IdentityAfter, accepted.ArchiveIdentity)
	r.InstallPlanLockMatched = modarchive.SameInstallPlan(prep.Plan, accepted.InstallPlan)
	r.SourceArchiveIdentityStable = prep.IdentityBefore.Stable && prep.IdentityAfter.Stable && sameConcreteIdentity(prep.IdentityBefore, prep.IdentityAfter)
	if !r.ArchiveContentLockMatched || !r.InstallPlanLockMatched || !r.SourceArchiveIdentityStable {
		return r, errors.New("formal canary archive/install-plan drift")
	}
	for _, e := range prep.Plan.Entries {
		low := strings.ToLower(e.TargetPath)
		if strings.HasSuffix(low, ".esp") || strings.HasSuffix(low, ".esm") || strings.HasSuffix(low, ".esl") {
			r.PluginCandidateCount++
		}
	}
	if r.PluginCandidateCount != 0 {
		return r, errors.New("formal canary synthetic archive contains plugin")
	}
	conflicts, err := scanAssetConflicts(accepted.ModsRoot, prep.Plan)
	if err != nil {
		return r, err
	}
	r.AssetConflictCount = len(conflicts)
	if r.AssetConflictCount != 0 {
		return r, fmt.Errorf("formal canary asset conflicts: %d", r.AssetConflictCount)
	}

	current, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: accepted.GameRoot, MO2Root: accepted.MO2Root, ProfileName: accepted.ProfileName, ProfileRoot: accepted.ProfileRoot, ModsRoot: accepted.ModsRoot, OverwriteRoot: accepted.OverwriteRoot, Archive: prep})
	if err != nil {
		return r, err
	}
	r.CurrentTargetBefore = current
	r.BlockedProcessesBefore = append([]string(nil), current.ProcessInventory.ActiveBlocked...)
	if len(r.BlockedProcessesBefore) != 0 {
		return r, errors.New("blocked process active before formal canary")
	}
	if !sameTargetForFormalCanary(current, accepted) {
		return r, errors.New("current target drifted from accepted RC6 preflight")
	}
	r.TargetPreflightLockMatched = true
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
		return r, errors.New("LOOT bridge identity drift")
	}

	entries, beforeBytes, beforeSHA, err := readCanonicalMO2Modlist(r.FormalModlistPath, p.CanonicalModlistHeader)
	if err != nil {
		return r, err
	}
	if !strings.EqualFold(beforeSHA, accepted.CurrentModlistSHA256) {
		return r, errors.New("formal modlist current hash drift")
	}
	proposed := buildProposedFormalModlist(beforeBytes, p.CanonicalModlistHeader, accepted.CandidateModlistEntry)
	if !strings.EqualFold(hashx.Bytes(proposed), accepted.ProposedModlistSHA256) {
		return r, errors.New("proposed modlist bytes drift from RC6")
	}
	pe, err := parseCanonicalMO2ModlistBytes(proposed, p.CanonicalModlistHeader)
	if err != nil {
		return r, err
	}
	if len(pe) != len(entries)+1 || len(pe) == 0 || pe[0].Name != accepted.CandidateModName || pe[0].Prefix != "+" || !orderedSuffixEqual(entries, pe[1:]) {
		return r, errors.New("formal canary proposed modlist serialization mismatch")
	}
	if !absent(accepted.CandidateModPath) || !absent(r.FormalTempPath) {
		return r, errors.New("formal canary path unexpectedly occupied")
	}
	dirs, files, err := formalCandidateWriteSet(accepted.CandidateModPath, p.CandidateOwnerMarker, prep.Plan)
	if err != nil {
		return r, err
	}
	allowed := append(append([]string{}, dirs...), files...)
	allowed = append(allowed, r.FormalTempPath, r.FormalModlistPath)
	allowed = uniqueSortedFold(allowed)
	if !samePathSet(allowed, accepted.ProspectiveMO2WriteSet) {
		return r, errors.New("formal canary write-set differs from accepted RC6 prospective set")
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
		return r, fmt.Errorf("formal canary recovery root is unsafe: %w", err)
	}
	if !absent(r.RecoveryJournalPath) || !absent(r.BackupPath) {
		return r, errors.New("formal canary recovery artifact already exists")
	}
	if err := writeExclusiveSync(r.BackupPath, beforeBytes, 0o600); err != nil {
		return r, err
	}
	bh, err := hashx.FileStable(r.BackupPath, 3)
	if err != nil || !strings.EqualFold(bh.SHA256, accepted.CurrentModlistSHA256) {
		_ = os.Remove(r.BackupPath)
		return r, errors.New("formal canary backup identity mismatch")
	}
	j := formalRecoveryJournal{SchemaVersion: "modops.v450-formal-activation-recovery-journal.v1", Version: buildinfo.Version, TransactionID: txid, MO2Root: accepted.MO2Root, ModsRoot: accepted.ModsRoot, FormalProfileRoot: accepted.ProfileRoot, FormalModlistPath: r.FormalModlistPath, CandidateModName: accepted.CandidateModName, CandidateModPath: accepted.CandidateModPath, FormalTempPath: r.FormalTempPath, BackupPath: r.BackupPath, BeforeModlistSHA256: accepted.CurrentModlistSHA256, ProposedModlistSHA256: accepted.ProposedModlistSHA256, OwnerMarker: p.CandidateOwnerMarker}
	if err := atomicx.WriteJSON(r.RecoveryJournalPath, j); err != nil {
		_ = os.Remove(r.BackupPath)
		return r, err
	}

	cleanupNeeded := true
	defer func() {
		if cleanupNeeded {
			if e := recoverFormalActivation(j, p); e != nil {
				if runErr == nil {
					runErr = e
				} else {
					runErr = fmt.Errorf("%v; rollback: %w", runErr, e)
				}
			}
		}
	}()
	r.RealMO2WriteAttempted = true
	r.CandidateRepositoryWriteAttempted = true
	owner, _ := json.Marshal(map[string]any{"schema_version": "modops.v450-formal-activation-owner.v1", "version": buildinfo.Version, "transaction_id": txid, "artifact_kind": "FORMAL_ACTIVATION_CANARY_MOD", "candidate_mod_name": accepted.CandidateModName})
	owner = append(owner, '\n')
	if err := rec.mkdir(accepted.CandidateModPath); err != nil {
		return r, err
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
	for _, e := range prep.Plan.Entries {
		b, err := os.ReadFile(filepath.Join(prep.StagingRoot, filepath.FromSlash(e.ArchivePath)))
		if err != nil {
			return r, err
		}
		if int64(len(b)) != e.SizeBytes {
			return r, fmt.Errorf("staged candidate size drift: %s", e.ArchivePath)
		}
		if err := formalRecordCreateSync(rec, filepath.Join(accepted.CandidateModPath, filepath.FromSlash(e.TargetPath)), b); err != nil {
			return r, err
		}
	}
	if err := validateFormalCandidatePayload(accepted.CandidateModPath, prep.Plan, prep.StagingRoot); err != nil {
		return r, err
	}
	r.CandidatePayloadValidated = true

	r.FormalProfileWriteAttempted = true
	r.ModActivationAttempted = true
	beforeInfo, err := os.Lstat(r.FormalModlistPath)
	if err != nil {
		return r, err
	}
	if !beforeInfo.Mode().IsRegular() || beforeInfo.Mode()&os.ModeSymlink != 0 {
		return r, errors.New("formal modlist is not a safe regular file")
	}
	formalPerm := beforeInfo.Mode().Perm()
	if err := rec.mark(r.FormalTempPath); err != nil {
		return r, err
	}
	if err := writeExclusiveSync(r.FormalTempPath, proposed, formalPerm); err != nil {
		return r, err
	}
	if err := rec.mark(r.FormalModlistPath); err != nil {
		return r, err
	}
	if err := atomicx.ReplacePrepared(r.FormalTempPath, r.FormalModlistPath); err != nil {
		return r, err
	}
	activeEntries, activeBytes, activeSHA, err := readCanonicalMO2Modlist(r.FormalModlistPath, p.CanonicalModlistHeader)
	if err != nil {
		return r, err
	}
	r.ActiveModlistSHA256 = activeSHA
	if !bytes.Equal(activeBytes, proposed) || !strings.EqualFold(activeSHA, accepted.ProposedModlistSHA256) {
		return r, errors.New("formal canary active modlist exact bytes mismatch")
	}
	for _, e := range activeEntries {
		if strings.EqualFold(e.Name, accepted.CandidateModName) {
			r.CandidateEntryCountDuringTransaction++
			if e.Prefix == "+" {
				r.CandidateEnabledDuringTransaction = true
			}
		}
	}
	r.ExistingEntriesPreservedDuringCanary = len(activeEntries) == len(entries)+1 && orderedSuffixEqual(entries, activeEntries[1:])
	if r.CandidateEntryCountDuringTransaction != 1 || !r.CandidateEnabledDuringTransaction || !r.ExistingEntriesPreservedDuringCanary {
		return r, errors.New("formal canary activation validation mismatch")
	}

	// Mandatory rollback is part of RC7 success, not an optional cleanup.
	if err := recoverFormalActivation(j, p); err != nil {
		return r, err
	}
	cleanupNeeded = false
	r.CandidateModRemoved = absent(accepted.CandidateModPath)
	r.FormalTempRemoved = absent(r.FormalTempPath)
	r.RecoveryJournalRemoved = absent(r.RecoveryJournalPath)
	r.BackupRemoved = absent(r.BackupPath)
	_, restoredBytes, restoredSHA, err := readCanonicalMO2Modlist(r.FormalModlistPath, p.CanonicalModlistHeader)
	if err != nil {
		return r, err
	}
	r.RestoredModlistSHA256 = restoredSHA
	if !bytes.Equal(restoredBytes, beforeBytes) || !strings.EqualFold(restoredSHA, accepted.CurrentModlistSHA256) {
		return r, errors.New("formal canary modlist rollback not byte exact")
	}
	after, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: accepted.GameRoot, MO2Root: accepted.MO2Root, ProfileName: accepted.ProfileName, ProfileRoot: accepted.ProfileRoot, ModsRoot: accepted.ModsRoot, OverwriteRoot: accepted.OverwriteRoot, Archive: prep})
	if err != nil {
		return r, err
	}
	r.CurrentTargetAfter = after
	r.BlockedProcessesAfter = append([]string(nil), after.ProcessInventory.ActiveBlocked...)
	if len(r.BlockedProcessesAfter) != 0 {
		return r, errors.New("blocked process active after formal canary")
	}
	r.BeforeFormalProfileSHA256 = current.FormalProfileSnapshot.Digest
	r.AfterFormalProfileSHA256 = after.FormalProfileSnapshot.Digest
	r.BeforeOverwriteSHA256 = current.OverwriteSnapshot.Digest
	r.AfterOverwriteSHA256 = after.OverwriteSnapshot.Digest
	r.BeforeModsInventorySHA256 = current.ModsTopLevelInventory.Digest
	r.AfterModsInventorySHA256 = after.ModsTopLevelInventory.Digest
	r.FormalProfileUnchangedAfterRollback = strings.EqualFold(r.BeforeFormalProfileSHA256, r.AfterFormalProfileSHA256) && strings.EqualFold(r.AfterFormalProfileSHA256, accepted.BeforeFormalProfileSHA256)
	r.OverwriteUnchanged = strings.EqualFold(r.BeforeOverwriteSHA256, r.AfterOverwriteSHA256) && strings.EqualFold(r.AfterOverwriteSHA256, accepted.BeforeOverwriteSHA256)
	r.ModsInventoryUnchangedAfterRollback = strings.EqualFold(r.BeforeModsInventorySHA256, r.AfterModsInventorySHA256) && strings.EqualFold(r.AfterModsInventorySHA256, accepted.BeforeModsInventorySHA256)
	r.ObservedMO2Writes = rec.sortedObserved()
	r.ExactMO2WriteSetMatch = rec.complete() && samePathSet(r.ObservedMO2Writes, r.AllowedMO2Writes)
	r.Passed = r.RC6AcceptanceParentLocked && r.TargetPreflightLockMatched && r.ArchiveContentLockMatched && r.InstallPlanLockMatched && r.LootBridgeIdentityMatched && r.CandidatePayloadValidated && r.CandidateEntryCountDuringTransaction == 1 && r.CandidateEnabledDuringTransaction && r.ExistingEntriesPreservedDuringCanary && r.ExactMO2WriteSetMatch && r.FormalProfileUnchangedAfterRollback && r.OverwriteUnchanged && r.ModsInventoryUnchangedAfterRollback && r.CandidateModRemoved && r.FormalTempRemoved && r.RecoveryJournalRemoved && r.BackupRemoved && r.SourceArchiveIdentityStable && len(r.BlockedProcessesBefore) == 0 && len(r.BlockedProcessesAfter) == 0 && r.RealMO2WriteAttempted && r.CandidateRepositoryWriteAttempted && r.FormalProfileWriteAttempted && r.ModActivationAttempted && !r.ProductionCandidateInstallAuthorized && !r.ProductionFormalProfileWriteAuthorized && !r.ProductionModActivationAuthorized && !r.LootCandidateSortExecuted && !r.LoadOrderApplied && !r.CloudCallsMade
	if !r.Passed {
		return r, errors.New("formal activation canary did not satisfy all gates")
	}
	return r, nil
}

func validateAcceptedFormalPreflight(r FormalActivationPreflightReport) error {
	if !r.Passed || r.Version != "0.2.0-preview.4.5.0.rc.6" || r.Phase != "FORMAL_PROFILE_ACTIVATION_PREFLIGHT" || !r.CurrentTargetRecheckPassed || !r.AcceptedRC3TargetIdentityMatched || !r.CandidateModAbsent || !r.CandidateModlistEntryAbsent || !r.CurrentModlistCanonical || !r.ProposedModlistExactOneEntryDelta || !r.ExistingEntryOrderAndStatePreserved || !r.CandidateInsertionContractMatched || !r.SerializationLockMatched || !r.PackageLocalArchiveOnly || !r.SourceArchiveIdentityStable || !r.InstallPlanLockMatched || !r.PluginFreeSyntheticCandidate || r.AssetConflictCount != 0 || !r.ProspectivePathsWithinSafetyBound || !r.RecoveryArtifactsOutsideMO2 || !r.ProtectedTargetsUnchanged || r.BlockedProcessesActive != 0 || r.CandidateRepositoryInstallAuthorized || r.FormalProfileWriteAuthorized || r.ProductionModActivationAuthorized || r.FormalWriteTransactionAvailable || r.LootCandidateSortExecuted || r.LoadOrderApplied || r.RealMO2WriteAttempted || r.CandidateRepositoryWriteAttempted || r.FormalProfileWriteAttempted || r.ModActivationAttempted || r.CloudCallsMade {
		return errors.New("accepted RC6 formal preflight is not a clean read-only transaction candidate")
	}
	return nil
}
func sameTargetForFormalCanary(c modarchive.TargetPreflightReport, a FormalActivationPreflightReport) bool {
	acceptedTarget := a.CurrentTargetRecheck.BeforeTarget
	return c.Passed &&
		strings.EqualFold(c.GameRoot, a.GameRoot) &&
		strings.EqualFold(c.MO2Root, a.MO2Root) &&
		c.ProfileName == a.ProfileName &&
		strings.EqualFold(c.ProfileRoot, a.ProfileRoot) &&
		strings.EqualFold(c.ModsRoot, a.ModsRoot) &&
		strings.EqualFold(c.OverwriteRoot, a.OverwriteRoot) &&
		sameTargetFileIdentity(c.ModOrganizerExe, acceptedTarget.ModOrganizerExe) &&
		sameTargetFileIdentity(c.ModOrganizerIni, acceptedTarget.ModOrganizerIni) &&
		strings.EqualFold(c.FormalProfileSnapshot.Digest, a.BeforeFormalProfileSHA256) &&
		strings.EqualFold(c.OverwriteSnapshot.Digest, a.BeforeOverwriteSHA256) &&
		strings.EqualFold(c.ModsTopLevelInventory.Digest, a.BeforeModsInventorySHA256)
}

func sameTargetFileIdentity(a, b modarchive.TargetFileIdentity) bool {
	return strings.EqualFold(a.Path, b.Path) && a.SizeBytes == b.SizeBytes && strings.EqualFold(a.SHA256, b.SHA256)
}
func formalCandidateWriteSet(root, owner string, plan modarchive.Plan) ([]string, []string, error) {
	dirs := map[string]bool{root: true}
	files := map[string]bool{filepath.Join(root, owner): true}
	for _, e := range plan.Entries {
		p := filepath.Join(root, filepath.FromSlash(e.TargetPath))
		if !pathWithin(root, p) {
			return nil, nil, errors.New("formal candidate payload escaped root")
		}
		files[p] = true
		d := filepath.Dir(p)
		for d != root {
			if !pathWithin(root, d) {
				return nil, nil, errors.New("formal candidate parent escaped root")
			}
			dirs[d] = true
			d = filepath.Dir(d)
		}
	}
	ds := keysByDepth(dirs)
	fs := sortedStringKeys(files)
	return ds, fs, nil
}
func samePathSet(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	norm := func(x string) string { return strings.ToLower(path.Clean(strings.ReplaceAll(x, "\\", "/"))) }
	m := map[string]int{}
	for _, x := range a {
		m[norm(x)]++
	}
	for _, x := range b {
		m[norm(x)]--
	}
	for _, v := range m {
		if v != 0 {
			return false
		}
	}
	return true
}
func formalRecordCreateSync(rec *qualificationRecorder, path string, data []byte) error {
	if err := rec.mark(path); err != nil {
		return err
	}
	return writeExclusiveSync(path, data, 0o600)
}

func writeExclusiveSync(path string, b []byte, perm os.FileMode) error {
	if err := filex.EnsureNoSymlinkComponents(filepath.Dir(path)); err != nil {
		return err
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, perm)
	if err != nil {
		return err
	}
	ok := false
	defer func() {
		_ = f.Close()
		if !ok {
			_ = os.Remove(path)
		}
	}()
	if _, err = f.Write(b); err != nil {
		return err
	}
	if err = f.Sync(); err != nil {
		return err
	}
	if err = f.Close(); err != nil {
		return err
	}
	ok = true
	return nil
}
func validateFormalCandidatePayload(root string, plan modarchive.Plan, stagingRoot string) error {
	files, err := filex.WalkRegularFiles(root)
	if err != nil {
		return err
	}
	expected := map[string]modarchive.PlanEntry{}
	for _, e := range plan.Entries {
		expected[strings.ToLower(filepath.ToSlash(e.TargetPath))] = e
	}
	// WalkRegularFiles returns portable paths relative to root, not absolute paths.
	// RC7 incorrectly passed those relative values back through filepath.Rel(root, f).
	// On Windows that fails when root is on a drive-qualified path; on other hosts it
	// can silently derive a path relative to the process working directory. Consume
	// the WalkRegularFiles contract directly and re-anchor only for filesystem I/O.
	for _, rel := range files {
		rs := filepath.ToSlash(rel)
		if strings.EqualFold(rs, ".modops-formal-activation-owner.json") {
			continue
		}
		e, ok := expected[strings.ToLower(rs)]
		if !ok {
			return fmt.Errorf("unexpected candidate payload: %s", rs)
		}
		candidatePath := filepath.Join(root, filepath.FromSlash(rel))
		if !pathWithin(root, candidatePath) {
			return fmt.Errorf("candidate payload escaped root: %s", rs)
		}
		h, err := hashx.FileStable(candidatePath, 3)
		if err != nil {
			return err
		}
		src := filepath.Join(stagingRoot, filepath.FromSlash(e.ArchivePath))
		sh, err := hashx.FileStable(src, 3)
		if err != nil {
			return err
		}
		if h.Size != e.SizeBytes || sh.Size != e.SizeBytes || !strings.EqualFold(h.SHA256, sh.SHA256) {
			return fmt.Errorf("candidate payload drift: %s", rs)
		}
		delete(expected, strings.ToLower(rs))
	}
	if len(expected) != 0 {
		return errors.New("candidate payload missing planned files")
	}
	return nil
}
func recoverFormalActivation(j formalRecoveryJournal, p FormalActivationCanaryPolicy) error {
	if j.SchemaVersion != "modops.v450-formal-activation-recovery-journal.v1" || j.Version != buildinfo.Version || !regexpTxID(j.TransactionID) || j.OwnerMarker != p.CandidateOwnerMarker {
		return errors.New("formal recovery journal identity mismatch")
	}
	if !pathWithin(j.ModsRoot, j.CandidateModPath) || filepath.Base(j.CandidateModPath) != j.CandidateModName || !pathWithin(j.FormalProfileRoot, j.FormalModlistPath) || filepath.Base(j.FormalModlistPath) != "modlist.txt" || !pathWithin(j.FormalProfileRoot, j.FormalTempPath) || pathWithin(j.MO2Root, j.BackupPath) {
		return errors.New("formal recovery path binding mismatch")
	}
	backup, err := os.ReadFile(j.BackupPath)
	if err != nil {
		return err
	}
	if !strings.EqualFold(hashx.Bytes(backup), j.BeforeModlistSHA256) {
		return errors.New("formal recovery backup hash mismatch")
	}
	if !absent(j.FormalTempPath) {
		i, err := os.Lstat(j.FormalTempPath)
		if err != nil {
			return err
		}
		if !i.Mode().IsRegular() || i.Mode()&os.ModeSymlink != 0 {
			return errors.New("formal recovery temp is unsafe")
		}
		_ = os.Remove(j.FormalTempPath)
	}
	cur, err := os.ReadFile(j.FormalModlistPath)
	if err != nil {
		return err
	}
	curSHA := hashx.Bytes(cur)
	if strings.EqualFold(curSHA, j.ProposedModlistSHA256) {
		curInfo, err := os.Lstat(j.FormalModlistPath)
		if err != nil {
			return err
		}
		if !curInfo.Mode().IsRegular() || curInfo.Mode()&os.ModeSymlink != 0 {
			return errors.New("formal recovery modlist is not a safe regular file")
		}
		if err := writeExclusiveSync(j.FormalTempPath, backup, curInfo.Mode().Perm()); err != nil {
			return err
		}
		if err := atomicx.ReplacePrepared(j.FormalTempPath, j.FormalModlistPath); err != nil {
			return err
		}
	} else if !strings.EqualFold(curSHA, j.BeforeModlistSHA256) {
		return errors.New("formal recovery refuses unknown modlist bytes")
	}
	if err := removeFormalOwnedCandidate(j.CandidateModPath, j.TransactionID, j.CandidateModName, p.CandidateOwnerMarker); err != nil {
		return err
	}
	restored, err := os.ReadFile(j.FormalModlistPath)
	if err != nil {
		return err
	}
	if !strings.EqualFold(hashx.Bytes(restored), j.BeforeModlistSHA256) {
		return errors.New("formal recovery restored modlist hash mismatch")
	}
	if err := os.Remove(j.BackupPath); err != nil && !os.IsNotExist(err) {
		return err
	}
	journal := filepath.Join(filepath.Dir(j.BackupPath), j.TransactionID+".json")
	if samePathFold(journal, filepath.Join(filepath.Dir(j.BackupPath), filepath.Base(journal))) {
		if err := os.Remove(journal); err != nil && !os.IsNotExist(err) {
			return err
		}
	}
	if d := filepath.Dir(j.BackupPath); d != "" {
		_ = os.Remove(d)
	}
	return nil
}
func removeFormalOwnedCandidate(root, txid, name, owner string) error {
	if absent(root) {
		return nil
	}
	if err := filex.EnsureNoSymlinkComponents(root); err != nil {
		return err
	}
	markerPath := filepath.Join(root, owner)
	if absent(markerPath) {
		// Safe only for an interruption after mkdir and before owner-marker commit.
		// os.Remove succeeds only when the candidate directory is still empty.
		return os.Remove(root)
	}
	if _, err := filex.WalkRegularFiles(root); err != nil {
		return err
	}
	var m struct {
		SchemaVersion    string `json:"schema_version"`
		Version          string `json:"version"`
		TransactionID    string `json:"transaction_id"`
		ArtifactKind     string `json:"artifact_kind"`
		CandidateModName string `json:"candidate_mod_name"`
	}
	if err := jsonx.ReadFile(markerPath, 64<<10, &m, true); err != nil {
		return err
	}
	if m.SchemaVersion != "modops.v450-formal-activation-owner.v1" || m.Version != buildinfo.Version || m.TransactionID != txid || m.ArtifactKind != "FORMAL_ACTIVATION_CANARY_MOD" || m.CandidateModName != name {
		return errors.New("formal candidate ownership mismatch")
	}
	return os.RemoveAll(root)
}
func regexpTxID(s string) bool {
	if len(s) != 12 {
		return false
	}
	for _, c := range s {
		if !(c >= '0' && c <= '9' || c >= 'a' && c <= 'f') {
			return false
		}
	}
	return true
}
func (r FormalActivationCanaryReport) Markdown() string {
	return fmt.Sprintf("# v4.5.0 RC8 Formal Profile Activation Canary Transaction\n\n- Passed: `%t`\n- Transaction: `%s`\n- RC6 parent locked: `%t`\n- Candidate: `%s`\n- Active proposed modlist: `%s`\n- Restored modlist: `%s`\n- Exact MO2 write set: `%t`\n- Candidate removed: `%t`\n- Formal Profile restored: `%t`\n- Overwrite unchanged: `%t`\n- MOD inventory restored: `%t`\n- Production activation authorised: `false`\n- LOOT sort/apply: `false`\n", r.Passed, r.TransactionID, r.RC6AcceptanceParentLocked, r.CandidateModName, r.ActiveModlistSHA256, r.RestoredModlistSHA256, r.ExactMO2WriteSetMatch, r.CandidateModRemoved, r.FormalProfileUnchangedAfterRollback, r.OverwriteUnchanged, r.ModsInventoryUnchangedAfterRollback)
}

type FormalActivationRecoveryReport struct {
	SchemaVersion     string   `json:"schema_version"`
	Version           string   `json:"version"`
	Recovered         bool     `json:"recovered"`
	TransactionID     string   `json:"transaction_id"`
	JournalPath       string   `json:"journal_path"`
	CandidateRemoved  bool     `json:"candidate_removed"`
	FormalTempRemoved bool     `json:"formal_temp_removed"`
	ModlistRestored   bool     `json:"modlist_restored"`
	BackupRemoved     bool     `json:"backup_removed"`
	JournalRemoved    bool     `json:"journal_removed"`
	BlockedProcesses  []string `json:"blocked_processes"`
}

func RecoverFormalActivationCanary(root string, accepted FormalActivationPreflightReport, rc6EvidenceSHA string) (FormalActivationRecoveryReport, error) {
	p, err := loadFormalActivationCanaryPolicy(root)
	if err != nil {
		return FormalActivationRecoveryReport{}, err
	}
	if _, err := loadFormalCanarySerializationLock(root); err != nil {
		return FormalActivationRecoveryReport{}, err
	}
	if err := validateAcceptedFormalPreflight(accepted); err != nil {
		return FormalActivationRecoveryReport{}, err
	}
	txid := strings.ToLower(hashx.String(strings.ToUpper(rc6EvidenceSHA) + "|" + accepted.CandidateModName + "|" + accepted.ProposedModlistSHA256)[:12])
	recoveryRoot := filepath.Join(filepath.Dir(root), p.RecoveryDirectoryName)
	if err := filex.EnsureNoSymlinkComponents(recoveryRoot); err != nil {
		return FormalActivationRecoveryReport{}, fmt.Errorf("formal recovery root is unsafe: %w", err)
	}
	journalPath := filepath.Join(recoveryRoot, txid+".json")
	var j formalRecoveryJournal
	if err := jsonx.ReadFile(journalPath, 1<<20, &j, true); err != nil {
		return FormalActivationRecoveryReport{}, err
	}
	expectedBackup := filepath.Join(recoveryRoot, txid+"-modlist.before.bin")
	expectedModlist := filepath.Join(accepted.ProfileRoot, "modlist.txt")
	if j.SchemaVersion != "modops.v450-formal-activation-recovery-journal.v1" || j.Version != buildinfo.Version || j.TransactionID != txid || !samePathFold(j.MO2Root, accepted.MO2Root) || !samePathFold(j.ModsRoot, accepted.ModsRoot) || !samePathFold(j.FormalProfileRoot, accepted.ProfileRoot) || !samePathFold(j.FormalModlistPath, expectedModlist) || !samePathFold(j.CandidateModPath, accepted.CandidateModPath) || j.CandidateModName != accepted.CandidateModName || !samePathFold(j.FormalTempPath, accepted.PlannedFormalTempPath) || !samePathFold(j.BackupPath, expectedBackup) || !strings.EqualFold(j.BeforeModlistSHA256, accepted.CurrentModlistSHA256) || !strings.EqualFold(j.ProposedModlistSHA256, accepted.ProposedModlistSHA256) || j.OwnerMarker != p.CandidateOwnerMarker {
		return FormalActivationRecoveryReport{}, errors.New("formal activation recovery journal does not match accepted RC6 candidate")
	}
	// Reuse the target adapter solely to prove that blocked processes are absent.
	stage, err := os.MkdirTemp("", "modops-v450-rc7-recover-check-*")
	if err != nil {
		return FormalActivationRecoveryReport{}, err
	}
	defer os.RemoveAll(stage)
	prep, err := modarchive.Prepare(filepath.Join(root, filepath.FromSlash(p.PackageLocalFixture.RelativePath)), filepath.Join(stage, "archive"))
	if err != nil {
		return FormalActivationRecoveryReport{}, err
	}
	cur, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: accepted.GameRoot, MO2Root: accepted.MO2Root, ProfileName: accepted.ProfileName, ProfileRoot: accepted.ProfileRoot, ModsRoot: accepted.ModsRoot, OverwriteRoot: accepted.OverwriteRoot, Archive: prep})
	if err != nil {
		return FormalActivationRecoveryReport{}, err
	}
	out := FormalActivationRecoveryReport{SchemaVersion: "modops.v450-formal-activation-recovery-report.v1", Version: buildinfo.Version, TransactionID: txid, JournalPath: journalPath, BlockedProcesses: append([]string(nil), cur.ProcessInventory.ActiveBlocked...)}
	if !cur.ProcessInventory.Evaluated || len(cur.ProcessInventory.ActiveBlocked) != 0 {
		return out, errors.New("blocked process active; formal recovery refused")
	}
	if err := recoverFormalActivation(j, p); err != nil {
		return out, err
	}
	out.CandidateRemoved = absent(accepted.CandidateModPath)
	out.FormalTempRemoved = absent(accepted.PlannedFormalTempPath)
	out.BackupRemoved = absent(expectedBackup)
	out.JournalRemoved = absent(journalPath)
	_, _, sha, err := readCanonicalMO2Modlist(expectedModlist, p.CanonicalModlistHeader)
	if err != nil {
		return out, err
	}
	out.ModlistRestored = strings.EqualFold(sha, accepted.CurrentModlistSHA256)
	out.Recovered = out.CandidateRemoved && out.FormalTempRemoved && out.BackupRemoved && out.JournalRemoved && out.ModlistRestored
	if !out.Recovered {
		return out, errors.New("formal activation recovery incomplete")
	}
	return out, nil
}

func VerifyFormalCanaryContracts(root string) error {
	if _, err := loadFormalActivationCanaryPolicy(root); err != nil {
		return err
	}
	if _, err := loadFormalCanarySerializationLock(root); err != nil {
		return err
	}
	return nil
}
