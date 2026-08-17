package modarchive

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
)

const PermanentCandidatePrefix = "_ModOpsPermanentCandidate-"

type AssetConflict struct {
	TargetPath string   `json:"target_path"`
	Providers  []string `json:"providers"`
}

type PermanentInstallPreflightReport struct {
	SchemaVersion                     string             `json:"schema_version"`
	Version                           string             `json:"version"`
	GeneratedAt                       time.Time          `json:"generated_at"`
	Passed                            bool               `json:"passed"`
	PreflightQualified                bool               `json:"preflight_qualified"`
	MO2Root                           string             `json:"mo2_root"`
	ProfileName                       string             `json:"profile_name"`
	ProfileRoot                       string             `json:"profile_root"`
	ModsRoot                          string             `json:"mods_root"`
	OverwriteRoot                     string             `json:"overwrite_root"`
	ModOrganizerExe                   TargetFileIdentity `json:"modorganizer_exe"`
	ModOrganizerIni                   TargetFileIdentity `json:"modorganizer_ini"`
	TargetIdentityMatched             bool               `json:"target_identity_matched"`
	RC5AcceptanceParentLocked         bool               `json:"rc5_acceptance_parent_locked"`
	ArchiveContentLockMatched         bool               `json:"archive_content_lock_matched"`
	InstallPlanLockMatched            bool               `json:"install_plan_lock_matched"`
	Archive                           Identity           `json:"archive_identity"`
	InstallPlan                       Plan               `json:"install_plan"`
	CandidateID                       string             `json:"candidate_id"`
	CandidateModName                  string             `json:"candidate_mod_name"`
	CandidateModPath                  string             `json:"candidate_mod_path"`
	CandidateModAbsent                bool               `json:"candidate_mod_absent"`
	FormalModlistPath                 string             `json:"formal_modlist_path"`
	FormalModlistSHA256               string             `json:"formal_modlist_sha256"`
	PlannedModlistEntry               string             `json:"planned_modlist_entry"`
	PlannedModlistEntryAbsent         bool               `json:"planned_modlist_entry_absent"`
	ProspectivePermanentMO2Writes     []string           `json:"prospective_permanent_mo2_writes"`
	ProspectiveWriteSetCount          int                `json:"prospective_write_set_count"`
	MaxProspectivePathLength          int                `json:"max_prospective_path_length"`
	ProspectivePathsWithinSafetyBound bool               `json:"prospective_paths_within_safety_bound"`
	AssetConflicts                    []AssetConflict    `json:"asset_conflicts"`
	AssetConflictCount                int                `json:"asset_conflict_count"`
	PluginCandidates                  []string           `json:"plugin_candidates"`
	PluginCandidateCount              int                `json:"plugin_candidate_count"`
	PluginFreeSyntheticCandidate      bool               `json:"plugin_free_synthetic_candidate"`
	BeforeFormalProfileSHA256         string             `json:"before_formal_profile_sha256"`
	AfterFormalProfileSHA256          string             `json:"after_formal_profile_sha256"`
	BeforeOverwriteSHA256             string             `json:"before_overwrite_sha256"`
	AfterOverwriteSHA256              string             `json:"after_overwrite_sha256"`
	BeforeModsTopLevelSHA256          string             `json:"before_mods_top_level_sha256"`
	AfterModsTopLevelSHA256           string             `json:"after_mods_top_level_sha256"`
	ProtectedTargetsUnchanged         bool               `json:"protected_targets_unchanged"`
	BlockedProcessesBefore            []string           `json:"blocked_processes_before"`
	BlockedProcessesAfter             []string           `json:"blocked_processes_after"`
	SourceArchiveIdentityStable       bool               `json:"source_archive_identity_stable"`
	RealMO2WriteAttempted             bool               `json:"real_mo2_write_attempted"`
	PermanentModInstallAttempted      bool               `json:"permanent_mod_install_attempted"`
	FormalProfileWriteAttempted       bool               `json:"formal_profile_write_attempted"`
	PermanentInstallAuthorized        bool               `json:"permanent_install_authorized"`
	FormalProfileWriteAuthorized      bool               `json:"formal_profile_write_authorized"`
	WriteTransactionAvailable         bool               `json:"write_transaction_available"`
	CloudCallsMade                    bool               `json:"cloud_calls_made"`
	Problems                          []string           `json:"problems,omitempty"`
}

func RunPermanentInstallPreflight(version string, prep Prepared, current, accepted TargetPreflightReport, acceptedPlan Plan) (PermanentInstallPreflightReport, error) {
	r := PermanentInstallPreflightReport{
		SchemaVersion:                "modops.v440-permanent-install-preflight.v1",
		Version:                      version,
		GeneratedAt:                  time.Now().UTC(),
		MO2Root:                      current.MO2Root,
		ProfileName:                  current.ProfileName,
		ProfileRoot:                  current.ProfileRoot,
		ModsRoot:                     current.ModsRoot,
		OverwriteRoot:                current.OverwriteRoot,
		ModOrganizerExe:              current.ModOrganizerExe,
		ModOrganizerIni:              current.ModOrganizerIni,
		Archive:                      prep.IdentityBefore,
		InstallPlan:                  prep.Plan,
		RC5AcceptanceParentLocked:    true,
		PermanentInstallAuthorized:   false,
		FormalProfileWriteAuthorized: false,
		WriteTransactionAvailable:    false,
		RealMO2WriteAttempted:        false,
		PermanentModInstallAttempted: false,
		FormalProfileWriteAttempted:  false,
		CloudCallsMade:               false,
	}
	if !current.Passed || !accepted.Passed {
		return r, errors.New("current or accepted target preflight is not PASS")
	}
	if !sameTargetIdentity(current, accepted) {
		return r, errors.New("real MO2 target identity drifted since accepted target preflight")
	}
	r.TargetIdentityMatched = true
	r.ArchiveContentLockMatched = SameContentIdentity(prep.IdentityBefore, accepted.Archive)
	r.InstallPlanLockMatched = SameInstallPlan(prep.Plan, acceptedPlan) && SameInstallPlan(prep.Plan, accepted.InstallPlan)
	if !r.ArchiveContentLockMatched || !r.InstallPlanLockMatched {
		return r, errors.New("archive content/install-plan lock mismatch")
	}

	processes := collectBlockedProcesses()
	if !processes.Evaluated {
		return r, errors.New("Windows process inventory was not evaluated")
	}
	r.BlockedProcessesBefore = append([]string(nil), processes.ActiveBlocked...)
	if len(r.BlockedProcessesBefore) != 0 {
		return r, fmt.Errorf("blocked process active before permanent-install preflight: %s", strings.Join(r.BlockedProcessesBefore, ", "))
	}

	r.BeforeFormalProfileSHA256 = current.FormalProfileSnapshot.Digest
	r.BeforeOverwriteSHA256 = current.OverwriteSnapshot.Digest
	r.BeforeModsTopLevelSHA256 = current.ModsTopLevelInventory.Digest

	r.CandidateID = strings.ToLower(hashx.String(strings.ToUpper(prep.IdentityBefore.SHA256) + "|" + strings.ToLower(current.MO2Root) + "|" + strings.ToLower(current.ProfileRoot) + "|v440rc6-permanent-preflight")[:12])
	r.CandidateModName = PermanentCandidatePrefix + r.CandidateID
	r.CandidateModPath = filepath.Join(current.ModsRoot, r.CandidateModName)
	if !pathWithin(current.ModsRoot, r.CandidateModPath) || filepath.Base(r.CandidateModPath) != r.CandidateModName {
		return r, errors.New("planned permanent candidate path is not canonical")
	}
	if err := filex.EnsureNoSymlinkComponents(r.CandidateModPath); err != nil {
		return r, fmt.Errorf("planned permanent candidate path safety: %w", err)
	}
	r.CandidateModAbsent = pathAbsent(r.CandidateModPath)
	if !r.CandidateModAbsent {
		return r, errors.New("planned permanent candidate MOD directory already exists")
	}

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
	r.PlannedModlistEntry = "+" + r.CandidateModName
	modlistData, err := os.ReadFile(modlistAbs)
	if err != nil {
		return r, err
	}
	r.PlannedModlistEntryAbsent = !modlistMentionsCandidate(modlistData, r.CandidateModName)
	if !r.PlannedModlistEntryAbsent {
		return r, errors.New("formal modlist already references planned permanent candidate")
	}

	r.ProspectivePermanentMO2Writes, r.MaxProspectivePathLength, err = prospectivePermanentWriteSet(current.MO2Root, r.CandidateModPath, prep.Plan)
	if err != nil {
		return r, err
	}
	r.ProspectiveWriteSetCount = len(r.ProspectivePermanentMO2Writes)
	r.ProspectivePathsWithinSafetyBound = r.MaxProspectivePathLength < filex.MaxPortablePath
	if !r.ProspectivePathsWithinSafetyBound {
		return r, fmt.Errorf("prospective permanent install path length %d exceeds safety bound", r.MaxProspectivePathLength)
	}

	r.AssetConflicts, err = scanAssetConflicts(current.ModsRoot, prep.Plan)
	if err != nil {
		return r, err
	}
	for _, c := range r.AssetConflicts {
		r.AssetConflictCount += len(c.Providers)
	}
	r.PluginCandidates = pluginCandidates(prep.Plan)
	r.PluginCandidateCount = len(r.PluginCandidates)
	r.PluginFreeSyntheticCandidate = r.PluginCandidateCount == 0
	if r.AssetConflictCount != 0 {
		return r, fmt.Errorf("synthetic permanent candidate unexpectedly conflicts with %d existing asset providers", r.AssetConflictCount)
	}
	if !r.PluginFreeSyntheticCandidate {
		return r, errors.New("RC6 permanent-install preflight synthetic candidate must contain no plugins")
	}

	curArchive, idErr := CaptureIdentity(prep.IdentityBefore.Path)
	r.SourceArchiveIdentityStable = idErr == nil && sameIdentity(prep.IdentityBefore, curArchive)
	if !r.SourceArchiveIdentityStable {
		return r, errors.New("source archive identity changed during permanent-install preflight")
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
	r.ProtectedTargetsUnchanged = r.BeforeFormalProfileSHA256 == r.AfterFormalProfileSHA256 &&
		r.BeforeOverwriteSHA256 == r.AfterOverwriteSHA256 &&
		r.BeforeModsTopLevelSHA256 == r.AfterModsTopLevelSHA256 &&
		r.AfterFormalProfileSHA256 == accepted.FormalProfileSnapshot.Digest &&
		r.AfterOverwriteSHA256 == accepted.OverwriteSnapshot.Digest &&
		r.AfterModsTopLevelSHA256 == accepted.ModsTopLevelInventory.Digest
	if !r.ProtectedTargetsUnchanged {
		return r, errors.New("protected target drift detected during permanent-install preflight")
	}

	endProcesses := collectBlockedProcesses()
	if !endProcesses.Evaluated {
		return r, errors.New("final Windows process inventory was not evaluated")
	}
	r.BlockedProcessesAfter = append([]string(nil), endProcesses.ActiveBlocked...)
	if len(r.BlockedProcessesAfter) != 0 {
		return r, fmt.Errorf("blocked process became active during permanent-install preflight: %s", strings.Join(r.BlockedProcessesAfter, ", "))
	}

	r.PreflightQualified = r.TargetIdentityMatched && r.ArchiveContentLockMatched && r.InstallPlanLockMatched &&
		r.CandidateModAbsent && r.PlannedModlistEntryAbsent && r.ProspectivePathsWithinSafetyBound &&
		r.AssetConflictCount == 0 && r.PluginFreeSyntheticCandidate && r.ProtectedTargetsUnchanged &&
		r.SourceArchiveIdentityStable && len(r.BlockedProcessesBefore) == 0 && len(r.BlockedProcessesAfter) == 0
	r.Passed = r.PreflightQualified
	if !r.Passed {
		return r, errors.New("permanent-install preflight contract failed")
	}
	return r, nil
}

func sameTargetIdentity(current, accepted TargetPreflightReport) bool {
	return current.MO2Root != "" && samePath(current.MO2Root, accepted.MO2Root) &&
		samePath(current.ProfileRoot, accepted.ProfileRoot) &&
		samePath(current.ModsRoot, accepted.ModsRoot) &&
		samePath(current.OverwriteRoot, accepted.OverwriteRoot) &&
		current.ProfileName == accepted.ProfileName &&
		current.ModOrganizerExe.SizeBytes == accepted.ModOrganizerExe.SizeBytes &&
		strings.EqualFold(current.ModOrganizerExe.SHA256, accepted.ModOrganizerExe.SHA256) &&
		current.ModOrganizerIni.SizeBytes == accepted.ModOrganizerIni.SizeBytes &&
		strings.EqualFold(current.ModOrganizerIni.SHA256, accepted.ModOrganizerIni.SHA256) &&
		current.FormalProfileSnapshot.Digest == accepted.FormalProfileSnapshot.Digest &&
		current.OverwriteSnapshot.Digest == accepted.OverwriteSnapshot.Digest &&
		current.ModsTopLevelInventory.Digest == accepted.ModsTopLevelInventory.Digest
}

func modlistMentionsCandidate(data []byte, candidate string) bool {
	for _, line := range strings.Split(strings.ReplaceAll(string(data), "\r\n", "\n"), "\n") {
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		if strings.HasPrefix(line, "+") || strings.HasPrefix(line, "-") {
			line = strings.TrimSpace(line[1:])
		}
		if strings.EqualFold(line, candidate) {
			return true
		}
	}
	return false
}

func prospectivePermanentWriteSet(mo2Root, candidatePath string, plan Plan) ([]string, int, error) {
	if !pathWithin(filepath.Join(mo2Root, "mods"), candidatePath) {
		return nil, 0, errors.New("candidate path escapes canonical MO2 mods root")
	}
	set := map[string]bool{}
	maxLen := len(filepath.Clean(candidatePath))
	add := func(abs string) error {
		if !pathWithin(mo2Root, abs) {
			return fmt.Errorf("prospective write escapes MO2 root: %s", abs)
		}
		if len(filepath.Clean(abs)) > maxLen {
			maxLen = len(filepath.Clean(abs))
		}
		rel, err := filepath.Rel(mo2Root, abs)
		if err != nil {
			return err
		}
		set[filepath.ToSlash(rel)] = true
		return nil
	}
	if err := add(candidatePath); err != nil {
		return nil, 0, err
	}
	for _, e := range plan.Entries {
		target := filepath.Join(candidatePath, filepath.FromSlash(e.TargetPath))
		if err := add(target); err != nil {
			return nil, 0, err
		}
		cur := filepath.Dir(target)
		for !samePath(cur, candidatePath) && pathWithin(candidatePath, cur) {
			if err := add(cur); err != nil {
				return nil, 0, err
			}
			cur = filepath.Dir(cur)
		}
	}
	out := sortedKeys(set)
	return out, maxLen, nil
}

func scanAssetConflicts(modsRoot string, plan Plan) ([]AssetConflict, error) {
	entries, err := os.ReadDir(modsRoot)
	if err != nil {
		return nil, err
	}
	if len(entries) > 4096 {
		return nil, errors.New("mods top-level entry count exceeds RC6 conflict-scan bound")
	}
	conflicts := make([]AssetConflict, 0, len(plan.Entries))
	for _, p := range plan.Entries {
		c := AssetConflict{TargetPath: p.TargetPath}
		for _, e := range entries {
			if !e.IsDir() {
				continue
			}
			if strings.HasPrefix(strings.ToLower(e.Name()), strings.ToLower(PermanentCandidatePrefix)) ||
				strings.HasPrefix(strings.ToLower(e.Name()), "_modopscanary-") {
				continue
			}
			providerRoot := filepath.Join(modsRoot, e.Name())
			if err := filex.EnsureNoSymlinkComponents(providerRoot); err != nil {
				return nil, err
			}
			target := filepath.Join(providerRoot, filepath.FromSlash(p.TargetPath))
			info, statErr := os.Lstat(target)
			if os.IsNotExist(statErr) {
				continue
			}
			if statErr != nil {
				return nil, statErr
			}
			if info.Mode()&os.ModeSymlink != 0 {
				return nil, fmt.Errorf("conflict path is symlinked: %s", target)
			}
			c.Providers = append(c.Providers, e.Name())
		}
		sort.Slice(c.Providers, func(i, j int) bool { return strings.ToLower(c.Providers[i]) < strings.ToLower(c.Providers[j]) })
		conflicts = append(conflicts, c)
	}
	sort.Slice(conflicts, func(i, j int) bool {
		return strings.ToLower(conflicts[i].TargetPath) < strings.ToLower(conflicts[j].TargetPath)
	})
	return conflicts, nil
}

func pluginCandidates(plan Plan) []string {
	var out []string
	for _, e := range plan.Entries {
		ext := strings.ToLower(filepath.Ext(e.TargetPath))
		if ext == ".esp" || ext == ".esm" || ext == ".esl" {
			out = append(out, e.TargetPath)
		}
	}
	sort.Strings(out)
	return out
}

func PermanentInstallPreflightMarkdown(r PermanentInstallPreflightReport) string {
	var b strings.Builder
	fmt.Fprintf(&b, "# v4.4.0 RC6 Permanent MOD Install Preflight\n\n")
	fmt.Fprintf(&b, "- Passed: `%t`\n- Qualified: `%t`\n", r.Passed, r.PreflightQualified)
	fmt.Fprintf(&b, "- Candidate: `%s`\n- Candidate path: `%s`\n", r.CandidateModName, r.CandidateModPath)
	fmt.Fprintf(&b, "- Candidate absent: `%t`\n- Planned modlist entry absent: `%t`\n", r.CandidateModAbsent, r.PlannedModlistEntryAbsent)
	fmt.Fprintf(&b, "- Prospective MO2 write-set: `%d` paths; max path `%d`\n", r.ProspectiveWriteSetCount, r.MaxProspectivePathLength)
	fmt.Fprintf(&b, "- Asset conflicts: `%d`\n- Plugin candidates: `%d`\n", r.AssetConflictCount, r.PluginCandidateCount)
	fmt.Fprintf(&b, "- Protected targets unchanged: `%t`\n- Source archive stable: `%t`\n", r.ProtectedTargetsUnchanged, r.SourceArchiveIdentityStable)
	fmt.Fprintf(&b, "- PERMANENT_INSTALL_AUTHORIZED=false\n- FORMAL_PROFILE_WRITE_AUTHORIZED=false\n- WRITE_TRANSACTION_AVAILABLE=false\n")
	fmt.Fprintf(&b, "- REAL_MO2_WRITE_ATTEMPTED=false\n- CLOUD_CALLS_MADE=false\n")
	return b.String()
}
