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
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modarchive"
)

type FormalActivationPreflightPolicy struct {
	SchemaVersion          string `json:"schema_version"`
	Phase                  string `json:"phase"`
	CandidateModPrefix     string `json:"candidate_mod_prefix"`
	CandidateOwnerMarker   string `json:"candidate_owner_marker"`
	FormalTempPrefix       string `json:"formal_temp_prefix"`
	CanonicalModlistHeader string `json:"canonical_modlist_header"`
	MaxWindowsPath         int    `json:"max_windows_path"`
	PackageLocalFixture    struct {
		Filename     string `json:"filename"`
		RelativePath string `json:"relative_path"`
		SizeBytes    int64  `json:"size_bytes"`
		SHA256       string `json:"sha256"`
	} `json:"package_local_fixture"`
	CandidateRepositoryInstallAuthorized bool `json:"candidate_repository_install_authorized"`
	FormalProfileWriteAuthorized         bool `json:"formal_profile_write_authorized"`
	ProductionModActivationAuthorized    bool `json:"production_mod_activation_authorized"`
	FormalWriteTransactionAvailable      bool `json:"formal_write_transaction_available"`
	LootCandidateSortAuthorized          bool `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized             bool `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                 bool `json:"cloud_calls_authorized"`
}

type FormalSerializationLock struct {
	SchemaVersion                 string `json:"schema_version"`
	Repository                    string `json:"repository"`
	CommitSHA                     string `json:"commit_sha"`
	SourcePath                    string `json:"source_path"`
	SourceBlobSHA                 string `json:"source_blob_sha"`
	WriterHeader                  string `json:"writer_header"`
	EnabledPrefix                 string `json:"enabled_prefix"`
	DisabledPrefix                string `json:"disabled_prefix"`
	ForeignPrefix                 string `json:"foreign_prefix"`
	NewRegularModPriorityContract string `json:"new_regular_mod_priority_contract"`
	WriterOrderContract           string `json:"writer_order_contract"`
	CandidateInsertionContract    string `json:"candidate_insertion_contract"`
	Policy                        string `json:"policy"`
}

type OrderedModlistEntry struct {
	Prefix string `json:"prefix"`
	Name   string `json:"name"`
	Line   string `json:"line"`
}

type FormalActivationPreflightReport struct {
	SchemaVersion                        string              `json:"schema_version"`
	Version                              string              `json:"version"`
	GeneratedAt                          time.Time           `json:"generated_at"`
	Passed                               bool                `json:"passed"`
	Phase                                string              `json:"phase"`
	RC5AcceptanceParentLocked            bool                `json:"rc5_acceptance_parent_locked"`
	RC5AcceptanceEvidenceSHA256          string              `json:"rc5_acceptance_evidence_sha256"`
	CurrentTargetRecheck                 Report              `json:"current_target_recheck"`
	CurrentTargetRecheckPassed           bool                `json:"current_target_recheck_passed"`
	AcceptedRC3TargetIdentityMatched     bool                `json:"accepted_rc3_target_identity_matched"`
	GameRoot                             string              `json:"game_root"`
	MO2Root                              string              `json:"mo2_root"`
	ProfileName                          string              `json:"profile_name"`
	ProfileRoot                          string              `json:"profile_root"`
	ModsRoot                             string              `json:"mods_root"`
	OverwriteRoot                        string              `json:"overwrite_root"`
	CandidateModName                     string              `json:"candidate_mod_name"`
	CandidateModPath                     string              `json:"candidate_mod_path"`
	CandidateModAbsent                   bool                `json:"candidate_mod_absent"`
	CandidateModlistEntry                string              `json:"candidate_modlist_entry"`
	CandidateModlistEntryAbsent          bool                `json:"candidate_modlist_entry_absent"`
	CanonicalModlistHeader               string              `json:"canonical_modlist_header"`
	CurrentModlistCanonical              bool                `json:"current_modlist_canonical"`
	CurrentModlistSHA256                 string              `json:"current_modlist_sha256"`
	CurrentModlistSizeBytes              int                 `json:"current_modlist_size_bytes"`
	CurrentModlistEntries                int                 `json:"current_modlist_entries"`
	CurrentModlistEnabled                int                 `json:"current_modlist_enabled"`
	CurrentModlistDisabled               int                 `json:"current_modlist_disabled"`
	CurrentModlistForeign                int                 `json:"current_modlist_foreign"`
	ProposedModlistSHA256                string              `json:"proposed_modlist_sha256"`
	ProposedModlistSizeBytes             int                 `json:"proposed_modlist_size_bytes"`
	ProposedModlistEntries               int                 `json:"proposed_modlist_entries"`
	ProposedModlistEnabled               int                 `json:"proposed_modlist_enabled"`
	ProposedModlistDisabled              int                 `json:"proposed_modlist_disabled"`
	ProposedModlistForeign               int                 `json:"proposed_modlist_foreign"`
	ProposedModlistExactOneEntryDelta    bool                `json:"proposed_modlist_exact_one_entry_delta"`
	ExistingEntryOrderAndStatePreserved  bool                `json:"existing_entry_order_and_state_preserved"`
	CandidateInsertionContractMatched    bool                `json:"candidate_insertion_contract_matched"`
	SerializationLockMatched             bool                `json:"serialization_lock_matched"`
	PackageLocalArchiveOnly              bool                `json:"package_local_archive_only"`
	ArchiveIdentity                      modarchive.Identity `json:"archive_identity"`
	SourceArchiveIdentityStable          bool                `json:"source_archive_identity_stable"`
	InstallPlan                          modarchive.Plan     `json:"install_plan"`
	InstallPlanLockMatched               bool                `json:"install_plan_lock_matched"`
	PluginCandidateCount                 int                 `json:"plugin_candidate_count"`
	PluginFreeSyntheticCandidate         bool                `json:"plugin_free_synthetic_candidate"`
	AssetConflicts                       []string            `json:"asset_conflicts,omitempty"`
	AssetConflictCount                   int                 `json:"asset_conflict_count"`
	ProspectiveRepositoryWriteSet        []string            `json:"prospective_repository_write_set"`
	ProspectiveRepositoryWriteSetCount   int                 `json:"prospective_repository_write_set_count"`
	PlannedFormalTempPath                string              `json:"planned_formal_temp_path"`
	PlannedFormalTempAbsent              bool                `json:"planned_formal_temp_absent"`
	ProspectiveFormalWriteSet            []string            `json:"prospective_formal_write_set"`
	ProspectiveFormalWriteSetCount       int                 `json:"prospective_formal_write_set_count"`
	ProspectiveMO2WriteSet               []string            `json:"prospective_mo2_write_set"`
	ProspectiveMO2WriteSetCount          int                 `json:"prospective_mo2_write_set_count"`
	ProspectivePathsWithinSafetyBound    bool                `json:"prospective_paths_within_safety_bound"`
	ProspectiveMaxPathLength             int                 `json:"prospective_max_path_length"`
	PlannedRecoveryJournalPath           string              `json:"planned_recovery_journal_path"`
	PlannedBackupPath                    string              `json:"planned_backup_path"`
	RecoveryArtifactsOutsideMO2          bool                `json:"recovery_artifacts_outside_mo2"`
	ProtectedTargetsUnchanged            bool                `json:"protected_targets_unchanged"`
	BeforeFormalProfileSHA256            string              `json:"before_formal_profile_sha256"`
	AfterFormalProfileSHA256             string              `json:"after_formal_profile_sha256"`
	BeforeOverwriteSHA256                string              `json:"before_overwrite_sha256"`
	AfterOverwriteSHA256                 string              `json:"after_overwrite_sha256"`
	BeforeModsInventorySHA256            string              `json:"before_mods_inventory_sha256"`
	AfterModsInventorySHA256             string              `json:"after_mods_inventory_sha256"`
	ProcessInventoryEvaluated            bool                `json:"process_inventory_evaluated"`
	BlockedProcessesActive               int                 `json:"blocked_processes_active"`
	FormalActivationTransactionCandidate bool                `json:"formal_activation_transaction_candidate"`
	CandidateRepositoryInstallAuthorized bool                `json:"candidate_repository_install_authorized"`
	FormalProfileWriteAuthorized         bool                `json:"formal_profile_write_authorized"`
	ProductionModActivationAuthorized    bool                `json:"production_mod_activation_authorized"`
	FormalWriteTransactionAvailable      bool                `json:"formal_write_transaction_available"`
	LootCandidateSortAuthorized          bool                `json:"loot_candidate_sort_authorized"`
	LootCandidateSortExecuted            bool                `json:"loot_candidate_sort_executed"`
	LoadOrderApplyAuthorized             bool                `json:"load_order_apply_authorized"`
	LoadOrderApplied                     bool                `json:"load_order_applied"`
	RealMO2WriteAttempted                bool                `json:"real_mo2_write_attempted"`
	CandidateRepositoryWriteAttempted    bool                `json:"candidate_repository_write_attempted"`
	FormalProfileWriteAttempted          bool                `json:"formal_profile_write_attempted"`
	ModActivationAttempted               bool                `json:"mod_activation_attempted"`
	CloudCallsMade                       bool                `json:"cloud_calls_made"`
	Problems                             []string            `json:"problems,omitempty"`
}

func loadFormalActivationPreflightPolicy(root string) (FormalActivationPreflightPolicy, error) {
	var p FormalActivationPreflightPolicy
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-formal-profile-activation-preflight-policy.json"), 1024*1024, &p, true); err != nil {
		return p, err
	}
	if p.SchemaVersion != "modops.v450-formal-profile-activation-preflight-policy.v1" || p.Phase != "FORMAL_PROFILE_ACTIVATION_PREFLIGHT" || p.CandidateModPrefix != "_ModOpsFormalActivationCandidate-" || p.CandidateOwnerMarker != ".modops-formal-activation-owner.json" || p.FormalTempPrefix != ".modops-formal-activation-" || p.CanonicalModlistHeader != "# This file was automatically generated by Mod Organizer." || p.MaxWindowsPath != 239 {
		return p, errors.New("formal activation preflight policy identity mismatch")
	}
	if p.CandidateRepositoryInstallAuthorized || p.FormalProfileWriteAuthorized || p.ProductionModActivationAuthorized || p.FormalWriteTransactionAvailable || p.LootCandidateSortAuthorized || p.LoadOrderApplyAuthorized || p.CloudCallsAuthorized {
		return p, errors.New("formal activation preflight policy authorizes a prohibited operation")
	}
	if p.PackageLocalFixture.Filename != "synthetic-harmless-mod.zip" || p.PackageLocalFixture.RelativePath != "fixtures/v440/synthetic-harmless-mod.zip" || p.PackageLocalFixture.SizeBytes != 852 || !strings.EqualFold(p.PackageLocalFixture.SHA256, "C5B958481464A367086F3C958657D50517F9DC1F0A9464BA3D5F079BC7DB51AF") {
		return p, errors.New("formal activation preflight fixture lock mismatch")
	}
	return p, nil
}

func loadFormalSerializationLock(root string) (FormalSerializationLock, error) {
	var l FormalSerializationLock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-mo2-formal-activation-serialization-lock.json"), 1024*1024, &l, true); err != nil {
		return l, err
	}
	if l.SchemaVersion != "modops.v450-mo2-formal-activation-serialization-lock.v1" || l.Repository != "ModOrganizer2/modorganizer" || l.CommitSHA != "4907704797c66b64aab98a8bc4643109e784633e" || l.SourcePath != "src/profile.cpp" || l.SourceBlobSHA != "4970f457f641021690e290dad07a3a081199d5d7" || l.WriterHeader != "# This file was automatically generated by Mod Organizer." || l.EnabledPrefix != "+" || l.DisabledPrefix != "-" || l.ForeignPrefix != "*" || l.NewRegularModPriorityContract != "NEW_REGULAR_MOD_NOT_IN_PROFILE_GETS_PRIORITY_ABOVE_KNOWN_REGULAR_MODS" || l.WriterOrderContract != "WRITE_REVERSE_PRIORITY_ORDER" || l.CandidateInsertionContract != "FIRST_STATUS_ENTRY_AFTER_CANONICAL_HEADER" || l.Policy != "READ_ONLY_EXACT_BYTE_CANDIDATE_ONLY_NO_FORMAL_WRITE" {
		return l, errors.New("MO2 formal activation serialization lock mismatch")
	}
	return l, nil
}

func RunFormalActivationPreflight(root string, acceptedRC3 Report, rc5EvidenceSHA string) (FormalActivationPreflightReport, error) {
	p, err := loadFormalActivationPreflightPolicy(root)
	if err != nil {
		return FormalActivationPreflightReport{}, err
	}
	_, err = loadFormalSerializationLock(root)
	if err != nil {
		return FormalActivationPreflightReport{}, err
	}
	r := FormalActivationPreflightReport{SchemaVersion: "modops.v450-formal-profile-activation-preflight.v1", Version: buildinfo.Version, GeneratedAt: time.Now().UTC(), Phase: p.Phase, RC5AcceptanceParentLocked: true, RC5AcceptanceEvidenceSHA256: strings.ToUpper(rc5EvidenceSHA), SerializationLockMatched: true, CandidateRepositoryInstallAuthorized: false, FormalProfileWriteAuthorized: false, ProductionModActivationAuthorized: false, FormalWriteTransactionAvailable: false, LootCandidateSortAuthorized: false, LootCandidateSortExecuted: false, LoadOrderApplyAuthorized: false, LoadOrderApplied: false, RealMO2WriteAttempted: false, CandidateRepositoryWriteAttempted: false, FormalProfileWriteAttempted: false, ModActivationAttempted: false, CloudCallsMade: false}
	if !acceptedRC3.Passed || acceptedRC3.Version != "0.2.0-preview.4.5.0.rc.3" || !acceptedRC3.ProtectedTargetsUnchanged || acceptedRC3.RealMO2WriteAttempted || acceptedRC3.FormalProfileWriteAttempted || acceptedRC3.ModActivationAttempted || acceptedRC3.CloudCallsMade || len(acceptedRC3.Modlist.ParseProblems) != 0 || len(acceptedRC3.Modlist.DuplicateNames) != 0 {
		return r, errors.New("accepted RC3 target preflight is not a clean read-only baseline")
	}
	current, err := Run(root)
	if err != nil {
		return r, fmt.Errorf("current activation target recheck: %w", err)
	}
	r.CurrentTargetRecheck = current
	r.CurrentTargetRecheckPassed = current.Passed
	if !current.Passed {
		return r, errors.New("current activation target recheck did not pass")
	}
	r.GameRoot = current.GameRoot
	r.MO2Root = current.MO2Root
	r.ProfileName = current.ProfileName
	r.ProfileRoot = current.ProfileRoot
	r.ModsRoot = current.ModsRoot
	r.OverwriteRoot = current.OverwriteRoot
	r.AcceptedRC3TargetIdentityMatched = sameTargetBaseline(current, acceptedRC3)
	if !r.AcceptedRC3TargetIdentityMatched {
		return r, errors.New("current target identity drifted from accepted RC3 baseline")
	}

	id := strings.ToLower(hashx.String(strings.ToLower(r.MO2Root) + "|" + strings.ToLower(r.ProfileRoot) + "|v450rc6-formal")[:12])
	r.CandidateModName = p.CandidateModPrefix + id
	r.CandidateModPath = filepath.Join(r.ModsRoot, r.CandidateModName)
	if !pathWithin(r.ModsRoot, r.CandidateModPath) {
		return r, errors.New("candidate MOD path escaped mods root")
	}
	if err := filex.EnsureNoSymlinkComponents(r.CandidateModPath); err != nil {
		return r, err
	}
	_, statErr := os.Lstat(r.CandidateModPath)
	r.CandidateModAbsent = os.IsNotExist(statErr)
	if statErr != nil && !os.IsNotExist(statErr) {
		return r, statErr
	}
	if !r.CandidateModAbsent {
		return r, errors.New("formal activation candidate MOD already exists")
	}
	r.CandidateModlistEntry = "+" + r.CandidateModName
	r.CandidateModlistEntryAbsent = !modlistMentions(filepath.Join(r.ProfileRoot, "modlist.txt"), r.CandidateModName)
	if !r.CandidateModlistEntryAbsent {
		return r, errors.New("formal modlist already mentions formal activation candidate")
	}

	entries, currentBytes, currentSHA, err := readCanonicalMO2Modlist(filepath.Join(r.ProfileRoot, "modlist.txt"), p.CanonicalModlistHeader)
	if err != nil {
		return r, err
	}
	r.CanonicalModlistHeader = p.CanonicalModlistHeader
	r.CurrentModlistCanonical = true
	r.CurrentModlistSHA256 = currentSHA
	r.CurrentModlistSizeBytes = len(currentBytes)
	for _, e := range entries {
		r.CurrentModlistEntries++
		switch e.Prefix {
		case "+":
			r.CurrentModlistEnabled++
		case "-":
			r.CurrentModlistDisabled++
		case "*":
			r.CurrentModlistForeign++
		}
	}
	if r.CurrentModlistEntries != acceptedRC3.Modlist.EntryCount || r.CurrentModlistEnabled != acceptedRC3.Modlist.EnabledCount || r.CurrentModlistDisabled != acceptedRC3.Modlist.DisabledCount || r.CurrentModlistForeign != acceptedRC3.Modlist.ForeignCount || !strings.EqualFold(r.CurrentModlistSHA256, acceptedRC3.Modlist.SHA256) {
		return r, errors.New("canonical current modlist semantics differ from accepted RC3")
	}
	proposed := buildProposedFormalModlist(currentBytes, p.CanonicalModlistHeader, r.CandidateModlistEntry)
	proposedEntries, err := parseCanonicalMO2ModlistBytes(proposed, p.CanonicalModlistHeader)
	if err != nil {
		return r, fmt.Errorf("proposed modlist: %w", err)
	}
	r.ProposedModlistSHA256 = strings.ToUpper(hashx.Bytes(proposed))
	r.ProposedModlistSizeBytes = len(proposed)
	for _, e := range proposedEntries {
		r.ProposedModlistEntries++
		switch e.Prefix {
		case "+":
			r.ProposedModlistEnabled++
		case "-":
			r.ProposedModlistDisabled++
		case "*":
			r.ProposedModlistForeign++
		}
	}
	r.ProposedModlistExactOneEntryDelta = r.ProposedModlistEntries == r.CurrentModlistEntries+1 && r.ProposedModlistEnabled == r.CurrentModlistEnabled+1 && r.ProposedModlistDisabled == r.CurrentModlistDisabled && r.ProposedModlistForeign == r.CurrentModlistForeign
	r.ExistingEntryOrderAndStatePreserved = orderedSuffixEqual(entries, proposedEntries[1:])
	r.CandidateInsertionContractMatched = len(proposedEntries) > 0 && proposedEntries[0].Prefix == "+" && proposedEntries[0].Name == r.CandidateModName && r.ProposedModlistExactOneEntryDelta && r.ExistingEntryOrderAndStatePreserved
	if !r.CandidateInsertionContractMatched {
		return r, errors.New("formal modlist candidate serialization contract mismatch")
	}

	staging, err := os.MkdirTemp("", "modops-v450-rc6-formal-preflight-*")
	if err != nil {
		return r, err
	}
	defer os.RemoveAll(staging)
	fixture := filepath.Join(root, filepath.FromSlash(p.PackageLocalFixture.RelativePath))
	prep, err := modarchive.Prepare(fixture, filepath.Join(staging, "archive"))
	if err != nil {
		return r, err
	}
	r.ArchiveIdentity = prep.IdentityAfter
	r.PackageLocalArchiveOnly = pathWithin(root, fixture) && prep.IdentityAfter.Filename == p.PackageLocalFixture.Filename && prep.IdentityAfter.SizeBytes == p.PackageLocalFixture.SizeBytes && strings.EqualFold(prep.IdentityAfter.SHA256, p.PackageLocalFixture.SHA256)
	r.SourceArchiveIdentityStable = prep.IdentityBefore.Stable && prep.IdentityAfter.Stable && prep.IdentityBefore.Path == prep.IdentityAfter.Path && prep.IdentityBefore.SizeBytes == prep.IdentityAfter.SizeBytes && prep.IdentityBefore.ModTimeUnixNano == prep.IdentityAfter.ModTimeUnixNano && strings.EqualFold(prep.IdentityBefore.SHA256, prep.IdentityAfter.SHA256)
	r.InstallPlan = prep.Plan
	r.InstallPlanLockMatched = modarchive.SameInstallPlan(prep.Plan, acceptedRC3.BeforeTarget.InstallPlan)
	if !r.PackageLocalArchiveOnly || !r.SourceArchiveIdentityStable || !r.InstallPlanLockMatched {
		return r, errors.New("formal activation candidate archive/install-plan lock mismatch")
	}
	for _, e := range prep.Plan.Entries {
		low := strings.ToLower(e.TargetPath)
		if strings.HasSuffix(low, ".esp") || strings.HasSuffix(low, ".esm") || strings.HasSuffix(low, ".esl") {
			r.PluginCandidateCount++
		}
	}
	r.PluginFreeSyntheticCandidate = r.PluginCandidateCount == 0
	if !r.PluginFreeSyntheticCandidate {
		return r, errors.New("formal activation synthetic candidate unexpectedly contains plugins")
	}
	r.AssetConflicts, err = scanAssetConflicts(r.ModsRoot, prep.Plan)
	if err != nil {
		return r, err
	}
	r.AssetConflictCount = len(r.AssetConflicts)
	if r.AssetConflictCount != 0 {
		return r, fmt.Errorf("formal activation synthetic candidate has %d asset conflicts", r.AssetConflictCount)
	}

	r.ProspectiveRepositoryWriteSet = prospectiveCandidateRepositoryWrites(r.CandidateModPath, p.CandidateOwnerMarker, prep.Plan)
	r.ProspectiveRepositoryWriteSetCount = len(r.ProspectiveRepositoryWriteSet)
	r.PlannedFormalTempPath = filepath.Join(r.ProfileRoot, p.FormalTempPrefix+id+".tmp")
	if !pathWithin(r.ProfileRoot, r.PlannedFormalTempPath) {
		return r, errors.New("planned formal temp escaped profile root")
	}
	if err := filex.EnsureNoSymlinkComponents(r.PlannedFormalTempPath); err != nil {
		return r, err
	}
	_, tempErr := os.Lstat(r.PlannedFormalTempPath)
	r.PlannedFormalTempAbsent = os.IsNotExist(tempErr)
	if tempErr != nil && !os.IsNotExist(tempErr) {
		return r, tempErr
	}
	if !r.PlannedFormalTempAbsent {
		return r, errors.New("planned formal temp path already exists")
	}
	r.ProspectiveFormalWriteSet = []string{r.PlannedFormalTempPath, filepath.Join(r.ProfileRoot, "modlist.txt")}
	r.ProspectiveFormalWriteSetCount = len(r.ProspectiveFormalWriteSet)
	r.ProspectiveMO2WriteSet = append(append([]string{}, r.ProspectiveRepositoryWriteSet...), r.ProspectiveFormalWriteSet...)
	r.ProspectiveMO2WriteSet = uniqueSortedFold(r.ProspectiveMO2WriteSet)
	r.ProspectiveMO2WriteSetCount = len(r.ProspectiveMO2WriteSet)
	r.ProspectivePathsWithinSafetyBound = true
	for _, x := range r.ProspectiveMO2WriteSet {
		if len(x) > r.ProspectiveMaxPathLength {
			r.ProspectiveMaxPathLength = len(x)
		}
		if len(x) > p.MaxWindowsPath || !pathWithin(r.MO2Root, x) {
			r.ProspectivePathsWithinSafetyBound = false
		}
	}
	if !r.ProspectivePathsWithinSafetyBound {
		return r, errors.New("prospective formal activation path set violates MO2/path bound")
	}
	recoveryRoot := filepath.Join(filepath.Dir(root), "ModOps-v450-Formal-Activation-Recovery")
	r.PlannedRecoveryJournalPath = filepath.Join(recoveryRoot, id+".json")
	r.PlannedBackupPath = filepath.Join(recoveryRoot, id+"-modlist.before.bin")
	r.RecoveryArtifactsOutsideMO2 = !pathWithin(r.MO2Root, r.PlannedRecoveryJournalPath) && !pathWithin(r.MO2Root, r.PlannedBackupPath)
	if !r.RecoveryArtifactsOutsideMO2 {
		return r, errors.New("planned recovery artifacts must remain outside MO2")
	}

	r.BeforeFormalProfileSHA256 = current.BeforeTarget.FormalProfileSnapshot.Digest
	r.AfterFormalProfileSHA256 = current.AfterTarget.FormalProfileSnapshot.Digest
	r.BeforeOverwriteSHA256 = current.BeforeTarget.OverwriteSnapshot.Digest
	r.AfterOverwriteSHA256 = current.AfterTarget.OverwriteSnapshot.Digest
	r.BeforeModsInventorySHA256 = current.BeforeTarget.ModsTopLevelInventory.Digest
	r.AfterModsInventorySHA256 = current.AfterTarget.ModsTopLevelInventory.Digest
	r.ProtectedTargetsUnchanged = current.ProtectedTargetsUnchanged && r.BeforeFormalProfileSHA256 == r.AfterFormalProfileSHA256 && r.BeforeOverwriteSHA256 == r.AfterOverwriteSHA256 && r.BeforeModsInventorySHA256 == r.AfterModsInventorySHA256
	r.ProcessInventoryEvaluated = current.BeforeTarget.ProcessInventory.Evaluated && current.AfterTarget.ProcessInventory.Evaluated
	r.BlockedProcessesActive = len(current.BeforeTarget.ProcessInventory.ActiveBlocked) + len(current.AfterTarget.ProcessInventory.ActiveBlocked)
	r.FormalActivationTransactionCandidate = true
	r.Passed = r.RC5AcceptanceParentLocked && r.CurrentTargetRecheckPassed && r.AcceptedRC3TargetIdentityMatched && r.CandidateModAbsent && r.CandidateModlistEntryAbsent && r.CurrentModlistCanonical && r.CandidateInsertionContractMatched && r.SerializationLockMatched && r.PackageLocalArchiveOnly && r.SourceArchiveIdentityStable && r.InstallPlanLockMatched && r.PluginFreeSyntheticCandidate && r.AssetConflictCount == 0 && r.ProspectiveRepositoryWriteSetCount > 0 && r.ProspectiveFormalWriteSetCount == 2 && r.PlannedFormalTempAbsent && r.ProspectivePathsWithinSafetyBound && r.RecoveryArtifactsOutsideMO2 && r.ProtectedTargetsUnchanged && r.ProcessInventoryEvaluated && r.BlockedProcessesActive == 0 && !r.CandidateRepositoryInstallAuthorized && !r.FormalProfileWriteAuthorized && !r.ProductionModActivationAuthorized && !r.FormalWriteTransactionAvailable && !r.LootCandidateSortAuthorized && !r.LootCandidateSortExecuted && !r.LoadOrderApplyAuthorized && !r.LoadOrderApplied && !r.RealMO2WriteAttempted && !r.CandidateRepositoryWriteAttempted && !r.FormalProfileWriteAttempted && !r.ModActivationAttempted && !r.CloudCallsMade
	if !r.Passed {
		return r, errors.New("formal profile activation preflight did not satisfy all gates")
	}
	return r, nil
}

func sameTargetBaseline(current, accepted Report) bool {
	return strings.EqualFold(current.MO2Root, accepted.MO2Root) && strings.EqualFold(current.ProfileRoot, accepted.ProfileRoot) && strings.EqualFold(current.ModsRoot, accepted.ModsRoot) && strings.EqualFold(current.OverwriteRoot, accepted.OverwriteRoot) && current.BeforeTarget.FormalProfileSnapshot.Digest == accepted.BeforeTarget.FormalProfileSnapshot.Digest && current.BeforeTarget.OverwriteSnapshot.Digest == accepted.BeforeTarget.OverwriteSnapshot.Digest && current.BeforeTarget.ModsTopLevelInventory.Digest == accepted.BeforeTarget.ModsTopLevelInventory.Digest && strings.EqualFold(current.Modlist.SHA256, accepted.Modlist.SHA256) && strings.EqualFold(current.Plugins.SHA256, accepted.Plugins.SHA256) && strings.EqualFold(current.LoadOrder.SHA256, accepted.LoadOrder.SHA256) && current.Modlist.EntryCount == accepted.Modlist.EntryCount && current.Modlist.ForeignCount == accepted.Modlist.ForeignCount && current.LootBridge.Passed && accepted.LootBridge.Passed && strings.EqualFold(current.LootBridge.LootCLI.SHA256, accepted.LootBridge.LootCLI.SHA256) && strings.EqualFold(current.LootBridge.Libloot.SHA256, accepted.LootBridge.Libloot.SHA256) && strings.EqualFold(current.LootBridge.Qt6Core.SHA256, accepted.LootBridge.Qt6Core.SHA256)
}

func readCanonicalMO2Modlist(path, header string) ([]OrderedModlistEntry, []byte, string, error) {
	abs, _, err := filex.RequireRegular(path)
	if err != nil {
		return nil, nil, "", err
	}
	h1, err := hashx.FileStable(abs, 3)
	if err != nil {
		return nil, nil, "", err
	}
	data, err := os.ReadFile(abs)
	if err != nil {
		return nil, nil, "", err
	}
	h2, err := hashx.FileStable(abs, 3)
	if err != nil {
		return nil, nil, "", err
	}
	rawSHA := strings.ToUpper(hashx.Bytes(data))
	if !h1.PathIdentityStable || !h2.PathIdentityStable || h1.Size != int64(len(data)) || h2.Size != int64(len(data)) || !strings.EqualFold(h1.SHA256, rawSHA) || !strings.EqualFold(h2.SHA256, rawSHA) {
		return nil, nil, "", errors.New("formal modlist identity changed during canonical read")
	}
	entries, err := parseCanonicalMO2ModlistBytes(data, header)
	if err != nil {
		return nil, nil, "", err
	}
	return entries, data, rawSHA, nil
}

func parseCanonicalMO2ModlistBytes(data []byte, header string) ([]OrderedModlistEntry, error) {
	if !utf8.Valid(data) {
		return nil, errors.New("modlist is not valid UTF-8")
	}
	if bytes.HasPrefix(data, []byte{0xEF, 0xBB, 0xBF}) {
		return nil, errors.New("canonical MO2 modlist must not contain UTF-8 BOM")
	}
	if bytes.Contains(data, []byte{'\r'}) && !bytes.Contains(data, []byte("\r\n")) {
		return nil, errors.New("modlist contains non-CRLF carriage return")
	}
	if bytes.Contains(bytes.ReplaceAll(data, []byte("\r\n"), nil), []byte{'\n'}) {
		return nil, errors.New("canonical MO2 modlist contains lone LF")
	}
	expectedHeader := []byte(header + "\r\n")
	if !bytes.HasPrefix(data, expectedHeader) {
		return nil, errors.New("canonical MO2 modlist header mismatch")
	}
	if !bytes.HasSuffix(data, []byte("\r\n")) {
		return nil, errors.New("canonical MO2 modlist must end with CRLF")
	}
	body := string(data[len(expectedHeader):])
	lines := strings.Split(body, "\r\n")
	if len(lines) == 0 || lines[len(lines)-1] != "" {
		return nil, errors.New("canonical MO2 modlist termination mismatch")
	}
	lines = lines[:len(lines)-1]
	seen := map[string]bool{}
	entries := make([]OrderedModlistEntry, 0, len(lines))
	for i, line := range lines {
		if len(line) < 2 {
			return nil, fmt.Errorf("canonical modlist line %d is empty/short", i+2)
		}
		p := line[:1]
		if p != "+" && p != "-" && p != "*" {
			return nil, fmt.Errorf("canonical modlist line %d has unsupported prefix %q", i+2, p)
		}
		name := line[1:]
		if strings.TrimSpace(name) != name || name == "" {
			return nil, fmt.Errorf("canonical modlist line %d has noncanonical MOD name spacing", i+2)
		}
		key := strings.ToLower(name)
		if seen[key] {
			return nil, fmt.Errorf("canonical modlist duplicate MOD name: %s", name)
		}
		seen[key] = true
		entries = append(entries, OrderedModlistEntry{Prefix: p, Name: name, Line: line})
	}
	canonical := []byte(header + "\r\n")
	for _, e := range entries {
		canonical = append(canonical, []byte(e.Line+"\r\n")...)
	}
	if !bytes.Equal(canonical, data) {
		return nil, errors.New("modlist bytes are not canonical MO2 writer form")
	}
	return entries, nil
}

func buildProposedFormalModlist(current []byte, header, entry string) []byte {
	prefix := []byte(header + "\r\n")
	out := make([]byte, 0, len(current)+len(entry)+2)
	out = append(out, prefix...)
	out = append(out, []byte(entry+"\r\n")...)
	out = append(out, current[len(prefix):]...)
	return out
}
func orderedSuffixEqual(a, b []OrderedModlistEntry) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i].Prefix != b[i].Prefix || a[i].Name != b[i].Name || a[i].Line != b[i].Line {
			return false
		}
	}
	return true
}
func prospectiveCandidateRepositoryWrites(root, owner string, plan modarchive.Plan) []string {
	set := map[string]bool{root: true, filepath.Join(root, owner): true}
	for _, e := range plan.Entries {
		p := filepath.Join(root, filepath.FromSlash(e.TargetPath))
		set[p] = true
		dir := filepath.Dir(p)
		for dir != root && pathWithin(root, dir) {
			set[dir] = true
			next := filepath.Dir(dir)
			if next == dir {
				break
			}
			dir = next
		}
	}
	out := make([]string, 0, len(set))
	for p := range set {
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool { return strings.ToLower(out[i]) < strings.ToLower(out[j]) })
	return out
}
func scanAssetConflicts(modsRoot string, plan modarchive.Plan) ([]string, error) {
	root, _, err := filex.RequireDirectory(modsRoot)
	if err != nil {
		return nil, err
	}
	dirs, err := os.ReadDir(root)
	if err != nil {
		return nil, err
	}
	if len(dirs) > 10000 {
		return nil, errors.New("mods root directory count exceeds bounded conflict scan")
	}
	var conflicts []string
	for _, d := range dirs {
		if d.Type()&os.ModeSymlink != 0 {
			return nil, fmt.Errorf("symlinked MOD entry is not allowed during conflict scan: %s", d.Name())
		}
		if !d.IsDir() {
			continue
		}
		base := filepath.Join(root, d.Name())
		if _, _, err := filex.RequireDirectory(base); err != nil {
			return nil, err
		}
		for _, e := range plan.Entries {
			p := filepath.Join(base, filepath.FromSlash(e.TargetPath))
			_, err := os.Lstat(p)
			if err == nil {
				conflicts = append(conflicts, filepath.ToSlash(filepath.Join(d.Name(), e.TargetPath)))
				if len(conflicts) > 256 {
					return nil, errors.New("asset conflict count exceeds bound")
				}
			} else if !os.IsNotExist(err) {
				return nil, err
			}
		}
	}
	sort.Slice(conflicts, func(i, j int) bool { return strings.ToLower(conflicts[i]) < strings.ToLower(conflicts[j]) })
	return conflicts, nil
}
func uniqueSortedFold(in []string) []string {
	m := map[string]string{}
	for _, p := range in {
		k := strings.ToLower(filepath.Clean(p))
		if _, ok := m[k]; !ok {
			m[k] = filepath.Clean(p)
		}
	}
	out := make([]string, 0, len(m))
	for _, p := range m {
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool { return strings.ToLower(out[i]) < strings.ToLower(out[j]) })
	return out
}
func (r FormalActivationPreflightReport) JSONBytes() ([]byte, error) {
	return json.MarshalIndent(r, "", "  ")
}
func (r FormalActivationPreflightReport) Markdown() string {
	var b strings.Builder
	fmt.Fprintf(&b, "# v4.5.0 RC6 Formal Profile Activation Preflight + Transaction Candidate\n\n- Passed: `%t`\n- RC5 Windows parent locked: `%t`\n- Target: `%s` / `%s`\n- Candidate: `%s` (absent=%t)\n- Current modlist: `%s` / %d entries\n- Proposed modlist: `%s` / %d entries\n- Exact one-entry delta: `%t`\n- Existing order/state preserved: `%t`\n- Asset conflicts: `%d`\n- Plugin candidates: `%d`\n- Prospective repository writes: `%d`\n- Prospective formal writes: `%d`\n- Prospective max path: `%d`\n- Protected targets unchanged: `%t`\n- Formal transaction candidate generated: `%t`\n- Formal Profile write authorised: `false`\n- Production MOD activation authorised: `false`\n- Formal write transaction available: `false`\n- Actual MO2 writes attempted: `false`\n", r.Passed, r.RC5AcceptanceParentLocked, r.MO2Root, r.ProfileRoot, r.CandidateModName, r.CandidateModAbsent, r.CurrentModlistSHA256, r.CurrentModlistEntries, r.ProposedModlistSHA256, r.ProposedModlistEntries, r.ProposedModlistExactOneEntryDelta, r.ExistingEntryOrderAndStatePreserved, r.AssetConflictCount, r.PluginCandidateCount, r.ProspectiveRepositoryWriteSetCount, r.ProspectiveFormalWriteSetCount, r.ProspectiveMaxPathLength, r.ProtectedTargetsUnchanged, r.FormalActivationTransactionCandidate)
	return b.String()
}

func VerifyFormalPreflightContracts(root string) error {
	if _, err := loadFormalActivationPreflightPolicy(root); err != nil {
		return err
	}
	if _, err := loadFormalSerializationLock(root); err != nil {
		return err
	}
	return nil
}
