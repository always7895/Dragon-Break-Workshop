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

	"skyrimmodops/supervisor/internal/filex"
)

type RealMO2CanaryReport struct {
	SchemaVersion                  string    `json:"schema_version"`
	Version                        string    `json:"version"`
	GeneratedAt                    time.Time `json:"generated_at"`
	Passed                         bool      `json:"passed"`
	TransactionResult              string    `json:"transaction_result"`
	TransactionID                  string    `json:"transaction_id"`
	TargetPreflightLockMatched     bool      `json:"target_preflight_lock_matched"`
	PackageLocalArchiveOnly        bool      `json:"package_local_archive_only"`
	Archive                        Identity  `json:"archive_identity"`
	InstallPlan                    Plan      `json:"install_plan"`
	MO2Root                        string    `json:"mo2_root"`
	FormalProfile                  string    `json:"formal_profile"`
	CanaryMod                      string    `json:"canary_mod"`
	CanaryProfile                  string    `json:"canary_profile"`
	ProfileCopyExcludedDirectories []string  `json:"profile_copy_excluded_directories"`
	BeforeFormalProfileSHA256      string    `json:"before_formal_profile_sha256"`
	AfterFormalProfileSHA256       string    `json:"after_formal_profile_sha256"`
	BeforeOverwriteSHA256          string    `json:"before_overwrite_sha256"`
	AfterOverwriteSHA256           string    `json:"after_overwrite_sha256"`
	BeforeModsTopLevelSHA256       string    `json:"before_mods_top_level_sha256"`
	AfterModsTopLevelSHA256        string    `json:"after_mods_top_level_sha256"`
	BlockedProcessesBefore         []string  `json:"blocked_processes_before"`
	BlockedProcessesAfter          []string  `json:"blocked_processes_after"`
	AllowedMO2Writes               []string  `json:"allowed_mo2_writes"`
	ObservedMO2Writes              []string  `json:"observed_mo2_writes"`
	ExactMO2WriteSetMatch          bool      `json:"exact_mo2_write_set_match"`
	SourceIdentityStable           bool      `json:"source_identity_stable"`
	CanaryValidationPassed         bool      `json:"canary_validation_passed"`
	RollbackSucceeded              bool      `json:"rollback_succeeded"`
	CanaryModRemoved               bool      `json:"canary_mod_removed"`
	CanaryProfileRemoved           bool      `json:"canary_profile_removed"`
	RecoveryJournalPath            string    `json:"recovery_journal_path"`
	RecoveryJournalRemoved         bool      `json:"recovery_journal_removed"`
	FormalProfileUnchanged         bool      `json:"formal_profile_unchanged"`
	OverwriteUnchanged             bool      `json:"overwrite_unchanged"`
	ModsTopLevelInventoryUnchanged bool      `json:"mods_top_level_inventory_unchanged"`
	RealMO2WriteAttempted          bool      `json:"real_mo2_write_attempted"`
	RealMO2WriteScope              string    `json:"real_mo2_write_scope"`
	PermanentModInstallAttempted   bool      `json:"permanent_mod_install_attempted"`
	FormalProfileWriteAttempted    bool      `json:"formal_profile_write_attempted"`
	CloudCallsMade                 bool      `json:"cloud_calls_made"`
	Problems                       []string  `json:"problems,omitempty"`
}

func RunRealMO2Canary(version string, prep Prepared, accepted TargetPreflightReport, recoveryJournal string) (RealMO2CanaryReport, error) {
	r := RealMO2CanaryReport{
		SchemaVersion: "modops.v440-real-mo2-canary-transaction.v1", Version: version, GeneratedAt: time.Now().UTC(),
		TransactionID: accepted.PreviewTransactionID, PackageLocalArchiveOnly: true, Archive: prep.IdentityBefore, InstallPlan: prep.Plan,
		MO2Root: accepted.MO2Root, FormalProfile: accepted.ProfileRoot, CanaryMod: accepted.PlannedCanaryMod, CanaryProfile: accepted.PlannedCanaryProfile,
		ProfileCopyExcludedDirectories: []string{"saves", "_saves"}, RecoveryJournalPath: recoveryJournal,
		RealMO2WriteAttempted: false, RealMO2WriteScope: "DISPOSABLE_CANARY_ONLY", PermanentModInstallAttempted: false,
		FormalProfileWriteAttempted: false, CloudCallsMade: false,
	}
	if !accepted.Passed || accepted.PreviewTransactionID == "" || !accepted.PlannedCanaryModAbsent || !accepted.PlannedCanaryProfileAbsent {
		return r, errors.New("accepted RC2 target preflight is incomplete")
	}
	if !samePath(filepath.Join(accepted.MO2Root, "mods", "_ModOpsCanary-"+accepted.PreviewTransactionID), accepted.PlannedCanaryMod) ||
		!samePath(filepath.Join(accepted.MO2Root, "profiles", "_ModOpsCanary-"+accepted.PreviewTransactionID), accepted.PlannedCanaryProfile) {
		return r, errors.New("accepted canary paths are not canonical")
	}
	if !pathAbsent(accepted.PlannedCanaryMod) || !pathAbsent(accepted.PlannedCanaryProfile) {
		return r, errors.New("planned canary path exists before transaction")
	}
	if !SameContentIdentity(prep.IdentityBefore, accepted.Archive) || !SameInstallPlan(prep.Plan, accepted.InstallPlan) {
		return r, errors.New("package-local archive content/install plan does not match accepted RC2 preflight lock")
	}
	processes := collectBlockedProcesses()
	if !processes.Evaluated {
		return r, errors.New("Windows process inventory was not evaluated")
	}
	r.BlockedProcessesBefore = append([]string(nil), processes.ActiveBlocked...)
	if len(processes.ActiveBlocked) != 0 {
		return r, fmt.Errorf("blocked process active before transaction: %s", strings.Join(processes.ActiveBlocked, ", "))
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
	r.BeforeFormalProfileSHA256, r.BeforeOverwriteSHA256, r.BeforeModsTopLevelSHA256 = beforeProfile.Digest, beforeOverwrite.Digest, beforeMods.Digest
	if beforeProfile.Digest != accepted.FormalProfileSnapshot.Digest || beforeOverwrite.Digest != accepted.OverwriteSnapshot.Digest || beforeMods.Digest != accepted.ModsTopLevelInventory.Digest {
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
		for _, e := range prep.Plan.Entries {
			src := filepath.Join(prep.StagingRoot, filepath.FromSlash(e.ArchivePath))
			dst := filepath.Join(accepted.PlannedCanaryMod, filepath.FromSlash(e.TargetPath))
			data, err := readBounded(src, e.SizeBytes)
			if err != nil {
				return err
			}
			if err := rec.create(dst, data); err != nil {
				return err
			}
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
		if err := validateCanary(prep, accepted.PlannedCanaryMod, accepted.PlannedCanaryProfile, accepted.PreviewTransactionID); err != nil {
			return err
		}
		r.CanaryValidationPassed = true
		mid := collectBlockedProcesses()
		if !mid.Evaluated || len(mid.ActiveBlocked) != 0 {
			return fmt.Errorf("blocked process became active during transaction: %v", mid.ActiveBlocked)
		}
		return nil
	}()
	r.ObservedMO2Writes = sortedKeys(rec.observed)
	r.ExactMO2WriteSetMatch = rec.complete()

	rollbackErr := rollbackRealOwned(accepted.PreviewTransactionID, accepted.PlannedCanaryMod, accepted.PlannedCanaryProfile)
	if rollbackErr == nil {
		r.RollbackSucceeded = true
	}
	if runErr != nil {
		r.Problems = append(r.Problems, "transaction: "+runErr.Error())
	}
	if rollbackErr != nil {
		r.Problems = append(r.Problems, "rollback: "+rollbackErr.Error())
	}

	_, modErr := os.Lstat(accepted.PlannedCanaryMod)
	r.CanaryModRemoved = os.IsNotExist(modErr)
	_, profErr := os.Lstat(accepted.PlannedCanaryProfile)
	r.CanaryProfileRemoved = os.IsNotExist(profErr)
	afterProfile, apErr := SnapshotTree(profile)
	afterOverwrite, aoErr := SnapshotTree(overwrite)
	afterMods, amErr := snapshotTopLevel(mods)
	if apErr != nil {
		r.Problems = append(r.Problems, "after formal profile snapshot: "+apErr.Error())
	} else {
		r.AfterFormalProfileSHA256 = afterProfile.Digest
	}
	if aoErr != nil {
		r.Problems = append(r.Problems, "after overwrite snapshot: "+aoErr.Error())
	} else {
		r.AfterOverwriteSHA256 = afterOverwrite.Digest
	}
	if amErr != nil {
		r.Problems = append(r.Problems, "after mods inventory: "+amErr.Error())
	} else {
		r.AfterModsTopLevelSHA256 = afterMods.Digest
	}
	r.FormalProfileUnchanged = apErr == nil && beforeProfile.Digest == afterProfile.Digest && afterProfile.Digest == accepted.FormalProfileSnapshot.Digest
	r.OverwriteUnchanged = aoErr == nil && beforeOverwrite.Digest == afterOverwrite.Digest && afterOverwrite.Digest == accepted.OverwriteSnapshot.Digest
	r.ModsTopLevelInventoryUnchanged = amErr == nil && beforeMods.Digest == afterMods.Digest && afterMods.Digest == accepted.ModsTopLevelInventory.Digest
	curArchive, idErr := CaptureIdentity(prep.IdentityBefore.Path)
	r.SourceIdentityStable = idErr == nil && sameIdentity(prep.IdentityBefore, curArchive)
	endProcesses := collectBlockedProcesses()
	if endProcesses.Evaluated {
		r.BlockedProcessesAfter = append([]string(nil), endProcesses.ActiveBlocked...)
	} else {
		r.Problems = append(r.Problems, "final process inventory unavailable")
	}

	if r.RollbackSucceeded && r.CanaryModRemoved && r.CanaryProfileRemoved {
		if err := os.Remove(recoveryJournal); err != nil && !os.IsNotExist(err) {
			r.Problems = append(r.Problems, "recovery journal cleanup: "+err.Error())
		}
		cleanupRecoveryDir(filepath.Dir(recoveryJournal))
	}
	_, journalErr := os.Lstat(recoveryJournal)
	r.RecoveryJournalRemoved = os.IsNotExist(journalErr)

	contract := runErr == nil && rollbackErr == nil && r.TargetPreflightLockMatched && r.CanaryValidationPassed && r.ExactMO2WriteSetMatch &&
		r.SourceIdentityStable && r.CanaryModRemoved && r.CanaryProfileRemoved && r.RecoveryJournalRemoved &&
		r.FormalProfileUnchanged && r.OverwriteUnchanged && r.ModsTopLevelInventoryUnchanged && endProcesses.Evaluated && len(endProcesses.ActiveBlocked) == 0
	if contract {
		r.Passed = true
		r.TransactionResult = "PASS_ROLLED_BACK"
		return r, nil
	}
	r.TransactionResult = "FAIL_CONTRACT"
	return r, errors.New("real MO2 canary transaction contract failed")
}

func realCanaryProfileFiles(profile string) ([]string, error) {
	files, err := filex.WalkRegularFiles(profile)
	if err != nil {
		return nil, err
	}
	out := make([]string, 0, len(files))
	for _, rel := range files {
		first := strings.ToLower(strings.Split(filepath.ToSlash(rel), "/")[0])
		if first == "saves" || first == "_saves" {
			continue
		}
		out = append(out, rel)
	}
	sort.Strings(out)
	required := map[string]bool{"modlist.txt": false, "plugins.txt": false, "loadorder.txt": false}
	for _, rel := range out {
		if _, ok := required[strings.ToLower(rel)]; ok {
			required[strings.ToLower(rel)] = true
		}
	}
	for name, ok := range required {
		if !ok {
			return nil, fmt.Errorf("profile copy missing required %s", name)
		}
	}
	return out, nil
}

func buildRealAllowed(mo2, canaryMod, canaryProfile string, p Plan, profileFiles []string) ([]string, error) {
	set := map[string]bool{}
	add := func(abs string) error {
		if !pathWithin(mo2, abs) {
			return fmt.Errorf("write path escapes MO2 root: %s", abs)
		}
		rel, err := filepath.Rel(mo2, abs)
		if err != nil {
			return err
		}
		set[filepath.ToSlash(rel)] = true
		return nil
	}
	addWithParents := func(abs, boundary string) error {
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
	if err := add(canaryMod); err != nil {
		return nil, err
	}
	if err := add(filepath.Join(canaryMod, ".modops-owner.json")); err != nil {
		return nil, err
	}
	for _, e := range p.Entries {
		if err := addWithParents(filepath.Join(canaryMod, filepath.FromSlash(e.TargetPath)), canaryMod); err != nil {
			return nil, err
		}
	}
	if err := add(canaryProfile); err != nil {
		return nil, err
	}
	if err := add(filepath.Join(canaryProfile, ".modops-owner.json")); err != nil {
		return nil, err
	}
	for _, rel := range profileFiles {
		if err := addWithParents(filepath.Join(canaryProfile, filepath.FromSlash(rel)), canaryProfile); err != nil {
			return nil, err
		}
	}
	return sortedKeys(set), nil
}

func writeRealRecoveryJournal(path string, accepted TargetPreflightReport) error {
	if path == "" {
		return errors.New("empty recovery journal path")
	}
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
	data, _ := json.MarshalIndent(map[string]any{
		"schema_version": "modops.v440-real-mo2-recovery-journal.v1", "transaction_id": accepted.PreviewTransactionID,
		"canary_mod": accepted.PlannedCanaryMod, "canary_profile": accepted.PlannedCanaryProfile,
		"formal_profile": accepted.ProfileRoot, "mo2_root": accepted.MO2Root,
	}, "", "  ")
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

func rollbackRealOwned(txid, mod, profile string) error {
	if err := removeOwned(profile, txid, "CANARY_PROFILE"); err != nil {
		return err
	}
	if err := removeOwned(mod, txid, "CANARY_MOD"); err != nil {
		return err
	}
	return nil
}

func cleanupRecoveryDir(dir string) {
	entries, err := os.ReadDir(dir)
	if err == nil && len(entries) == 0 {
		_ = os.Remove(dir)
	}
}

func RealMO2CanaryMarkdown(r RealMO2CanaryReport) string {
	var b strings.Builder
	b.WriteString("# v4.4.0 RC4 Real MO2 Canary Requalification\n\n")
	fmt.Fprintf(&b, "- Passed: `%t`\n- Result: `%s`\n- Transaction: `%s`\n", r.Passed, r.TransactionResult, r.TransactionID)
	fmt.Fprintf(&b, "- Canary MOD removed: `%t`\n- Canary Profile removed: `%t`\n- Exact MO2 write-set: `%t`\n", r.CanaryModRemoved, r.CanaryProfileRemoved, r.ExactMO2WriteSetMatch)
	fmt.Fprintf(&b, "- Formal Profile unchanged: `%t`\n- Overwrite unchanged: `%t`\n- Mods top-level inventory unchanged: `%t`\n", r.FormalProfileUnchanged, r.OverwriteUnchanged, r.ModsTopLevelInventoryUnchanged)
	fmt.Fprintf(&b, "- Real MO2 write scope: `%s`\n- Permanent install attempted: `%t`\n- Formal Profile write attempted: `%t`\n- Cloud calls: `%t`\n", r.RealMO2WriteScope, r.PermanentModInstallAttempted, r.FormalProfileWriteAttempted, r.CloudCallsMade)
	return b.String()
}
