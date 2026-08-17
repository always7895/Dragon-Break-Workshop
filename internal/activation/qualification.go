package activation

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
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modarchive"
)

type QualificationPolicy struct {
	SchemaVersion                     string   `json:"schema_version"`
	Phase                             string   `json:"phase"`
	QualificationModPrefix            string   `json:"qualification_mod_prefix"`
	QualificationProfilePrefix        string   `json:"qualification_profile_prefix"`
	ProfileCopyExcludedDirectories    []string `json:"profile_copy_excluded_directories"`
	RealMO2WriteScope                 string   `json:"real_mo2_write_scope"`
	ModActivationScope                string   `json:"mod_activation_scope"`
	FormalProfileWriteAuthorized      bool     `json:"formal_profile_write_authorized"`
	ProductionModActivationAuthorized bool     `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized       bool     `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized          bool     `json:"load_order_apply_authorized"`
	CloudCallsAuthorized              bool     `json:"cloud_calls_authorized"`
	PackageLocalFixture               struct {
		Filename     string `json:"filename"`
		RelativePath string `json:"relative_path"`
		SizeBytes    int64  `json:"size_bytes"`
		SHA256       string `json:"sha256"`
	} `json:"package_local_fixture"`
}

type QualificationReport struct {
	SchemaVersion                     string    `json:"schema_version"`
	Version                           string    `json:"version"`
	GeneratedAt                       time.Time `json:"generated_at"`
	Passed                            bool      `json:"passed"`
	Phase                             string    `json:"phase"`
	TransactionResult                 string    `json:"transaction_result"`
	TransactionID                     string    `json:"transaction_id"`
	AcceptedRC3EvidenceSHA256         string    `json:"accepted_rc3_evidence_sha256"`
	TargetPreflightLockMatched        bool      `json:"target_preflight_lock_matched"`
	ArchiveContentLockMatched         bool      `json:"archive_content_lock_matched"`
	InstallPlanLockMatched            bool      `json:"install_plan_lock_matched"`
	LootBridgeIdentityMatched         bool      `json:"loot_bridge_identity_matched"`
	MO2Root                           string    `json:"mo2_root"`
	FormalProfile                     string    `json:"formal_profile"`
	QualificationMod                  string    `json:"qualification_mod"`
	QualificationProfile              string    `json:"qualification_profile"`
	ProfileCopyExcludedDirectories    []string  `json:"profile_copy_excluded_directories"`
	AllowedMO2Writes                  []string  `json:"allowed_mo2_writes"`
	ObservedMO2Writes                 []string  `json:"observed_mo2_writes"`
	ExactMO2WriteSetMatch             bool      `json:"exact_mo2_write_set_match"`
	SourceArchiveIdentityStable       bool      `json:"source_archive_identity_stable"`
	QualificationValidationPassed     bool      `json:"qualification_validation_passed"`
	DisposableModlistEntry            string    `json:"disposable_modlist_entry"`
	DisposableModlistEntryCount       int       `json:"disposable_modlist_entry_count"`
	DisposableModlistEnabled          bool      `json:"disposable_modlist_enabled"`
	DisposableModlistStats            ListStats `json:"disposable_modlist_stats"`
	QualificationModRemoved           bool      `json:"qualification_mod_removed"`
	QualificationProfileRemoved       bool      `json:"qualification_profile_removed"`
	RecoveryJournalPath               string    `json:"recovery_journal_path"`
	RecoveryJournalRemoved            bool      `json:"recovery_journal_removed"`
	FormalProfileUnchanged            bool      `json:"formal_profile_unchanged"`
	OverwriteUnchanged                bool      `json:"overwrite_unchanged"`
	ModsInventoryUnchanged            bool      `json:"mods_inventory_unchanged"`
	RealMO2WriteAttempted             bool      `json:"real_mo2_write_attempted"`
	RealMO2WriteScope                 string    `json:"real_mo2_write_scope"`
	FormalProfileWriteAttempted       bool      `json:"formal_profile_write_attempted"`
	FormalProfileWriteAuthorized      bool      `json:"formal_profile_write_authorized"`
	ModActivationAttempted            bool      `json:"mod_activation_attempted"`
	ModActivationScope                string    `json:"mod_activation_scope"`
	ProductionModActivationAuthorized bool      `json:"production_mod_activation_authorized"`
	LootCandidateSortExecuted         bool      `json:"loot_candidate_sort_executed"`
	LoadOrderApplied                  bool      `json:"load_order_applied"`
	CloudCallsMade                    bool      `json:"cloud_calls_made"`
	Problems                          []string  `json:"problems,omitempty"`
}

func (r QualificationReport) Markdown() string {
	return fmt.Sprintf("# Skyrim ModOps TW v4.5.0 RC4 Isolated Activation Qualification\n\n- Result: `%s`\n- Transaction: `%s`\n- Target lock: `%t`\n- Exact MO2 write set: `%t`\n- Disposable MOD removed: `%t`\n- Disposable Profile removed: `%t`\n- Formal Profile unchanged: `%t`\n- Overwrite unchanged: `%t`\n- MOD inventory unchanged: `%t`\n- Formal Profile write attempted: `%t`\n- Production activation authorized: `%t`\n- LOOT candidate sort executed: `%t`\n- Cloud calls made: `%t`\n", r.TransactionResult, r.TransactionID, r.TargetPreflightLockMatched, r.ExactMO2WriteSetMatch, r.QualificationModRemoved, r.QualificationProfileRemoved, r.FormalProfileUnchanged, r.OverwriteUnchanged, r.ModsInventoryUnchanged, r.FormalProfileWriteAttempted, r.ProductionModActivationAuthorized, r.LootCandidateSortExecuted, r.CloudCallsMade)
}

func loadQualificationPolicy(root string) (QualificationPolicy, error) {
	var p QualificationPolicy
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-isolated-activation-qualification-policy.json"), 1024*1024, &p, true); err != nil {
		return p, err
	}
	if p.SchemaVersion != "modops.v450-isolated-activation-qualification-policy.v1" || p.Phase != "ISOLATED_ACTIVATION_QUALIFICATION" || p.QualificationModPrefix != "_ModOpsActivationQualification-" || p.QualificationProfilePrefix != "_ModOpsActivationProfile-" || p.RealMO2WriteScope != "DISPOSABLE_QUALIFICATION_MOD_AND_PROFILE_ONLY" || p.ModActivationScope != "DISPOSABLE_PROFILE_ONLY" || p.FormalProfileWriteAuthorized || p.ProductionModActivationAuthorized || p.LootCandidateSortAuthorized || p.LoadOrderApplyAuthorized || p.CloudCallsAuthorized {
		return p, errors.New("v4.5.0 RC4 isolated activation qualification policy mismatch")
	}
	if len(p.ProfileCopyExcludedDirectories) != 2 || !containsFold(p.ProfileCopyExcludedDirectories, "saves") || !containsFold(p.ProfileCopyExcludedDirectories, "_saves") {
		return p, errors.New("qualification profile save exclusion contract mismatch")
	}
	if p.PackageLocalFixture.Filename != "synthetic-harmless-mod.zip" || filepath.ToSlash(p.PackageLocalFixture.RelativePath) != "fixtures/v440/synthetic-harmless-mod.zip" || p.PackageLocalFixture.SizeBytes != 852 || !strings.EqualFold(p.PackageLocalFixture.SHA256, "C5B958481464A367086F3C958657D50517F9DC1F0A9464BA3D5F079BC7DB51AF") {
		return p, errors.New("qualification package-local fixture lock mismatch")
	}
	return p, nil
}

func RunIsolatedQualification(root string, accepted Report, acceptedEvidenceSHA256, recoveryJournal string) (QualificationReport, error) {
	p, err := loadQualificationPolicy(root)
	if err != nil {
		return QualificationReport{}, err
	}
	r := QualificationReport{SchemaVersion: "modops.v450-isolated-activation-qualification.v1", Version: buildinfo.Version, GeneratedAt: time.Now().UTC(), Phase: p.Phase, TransactionResult: "", AcceptedRC3EvidenceSHA256: strings.ToUpper(acceptedEvidenceSHA256), MO2Root: accepted.MO2Root, FormalProfile: accepted.ProfileRoot, ProfileCopyExcludedDirectories: append([]string(nil), p.ProfileCopyExcludedDirectories...), RecoveryJournalPath: recoveryJournal, RealMO2WriteAttempted: false, RealMO2WriteScope: p.RealMO2WriteScope, FormalProfileWriteAttempted: false, FormalProfileWriteAuthorized: false, ModActivationAttempted: false, ModActivationScope: p.ModActivationScope, ProductionModActivationAuthorized: false, LootCandidateSortExecuted: false, LoadOrderApplied: false, CloudCallsMade: false}
	if !accepted.Passed || accepted.Version != "0.2.0-preview.4.5.0.rc.3" || !accepted.QualificationModAbsent || !accepted.ProspectiveModlistEntryAbsent || !accepted.ProtectedTargetsUnchanged || len(accepted.Modlist.ParseProblems) != 0 || accepted.Modlist.ForeignCount != 8 {
		return r, errors.New("accepted RC3 target preflight is incomplete")
	}
	if !strings.HasPrefix(accepted.QualificationModName, p.QualificationModPrefix) {
		return r, errors.New("accepted qualification MOD name prefix mismatch")
	}
	txid := strings.TrimPrefix(accepted.QualificationModName, p.QualificationModPrefix)
	if len(txid) != 12 {
		return r, errors.New("accepted activation transaction id length mismatch")
	}
	r.TransactionID = txid
	r.QualificationMod = filepath.Join(accepted.ModsRoot, accepted.QualificationModName)
	r.QualificationProfile = filepath.Join(accepted.MO2Root, "profiles", p.QualificationProfilePrefix+txid)
	r.DisposableModlistEntry = "+" + accepted.QualificationModName
	if !within(accepted.ModsRoot, r.QualificationMod) || !within(filepath.Join(accepted.MO2Root, "profiles"), r.QualificationProfile) {
		return r, errors.New("derived qualification path escaped canonical MO2 root")
	}
	if !absent(r.QualificationMod) || !absent(r.QualificationProfile) {
		return r, errors.New("qualification MOD/Profile path already exists")
	}

	stage, err := os.MkdirTemp("", "modops-v450-rc4-qualification-*")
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
		return r, errors.New("qualification fixture size/type mismatch")
	}
	fh, err := hashx.FileStable(fixture, 3)
	if err != nil {
		return r, err
	}
	if !strings.EqualFold(fh.SHA256, p.PackageLocalFixture.SHA256) {
		return r, errors.New("qualification fixture SHA-256 mismatch")
	}
	prep, err := modarchive.Prepare(fixture, filepath.Join(stage, "archive"))
	if err != nil {
		return r, err
	}
	r.ArchiveContentLockMatched = modarchive.SameContentIdentity(prep.IdentityBefore, accepted.BeforeTarget.Archive)
	r.InstallPlanLockMatched = modarchive.SameInstallPlan(prep.Plan, accepted.BeforeTarget.InstallPlan)
	if !r.ArchiveContentLockMatched || !r.InstallPlanLockMatched {
		return r, errors.New("package-local qualification archive content/install plan drifted from accepted RC3 target preflight")
	}

	current, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: accepted.GameRoot, MO2Root: accepted.MO2Root, ProfileName: accepted.ProfileName, ProfileRoot: accepted.ProfileRoot, ModsRoot: accepted.ModsRoot, OverwriteRoot: accepted.OverwriteRoot, Archive: prep})
	if err != nil {
		return r, err
	}
	if !sameAcceptedTarget(current, accepted.BeforeTarget) {
		return r, errors.New("real MO2 target drifted since accepted RC3 preflight")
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
	r.LootBridgeIdentityMatched = loot.Passed && strings.EqualFold(loot.LootCLI.SHA256, accepted.LootBridge.LootCLI.SHA256) && strings.EqualFold(loot.Libloot.SHA256, accepted.LootBridge.Libloot.SHA256) && strings.EqualFold(loot.Qt6Core.SHA256, accepted.LootBridge.Qt6Core.SHA256)
	if !r.LootBridgeIdentityMatched {
		return r, errors.New("LOOT bridge identity drifted since accepted RC3 preflight")
	}

	profileFiles, err := qualificationProfileFiles(accepted.ProfileRoot, p.ProfileCopyExcludedDirectories)
	if err != nil {
		return r, err
	}
	dirs, files, err := qualificationWriteSet(accepted.MO2Root, r.QualificationMod, r.QualificationProfile, prep.Plan, profileFiles)
	if err != nil {
		return r, err
	}
	allowed := append(append([]string(nil), dirs...), files...)
	sort.Strings(allowed)
	r.AllowedMO2Writes = allowed
	rec := newQualificationRecorder(accepted.MO2Root, allowed)

	if strings.TrimSpace(recoveryJournal) == "" {
		return r, errors.New("recovery journal path is required")
	}
	if _, err := os.Lstat(recoveryJournal); !os.IsNotExist(err) {
		if err == nil {
			return r, errors.New("recovery journal already exists")
		}
		return r, err
	}
	journal := map[string]any{"schema_version": "modops.v450-isolated-activation-recovery-journal.v1", "version": buildinfo.Version, "transaction_id": txid, "mo2_root": accepted.MO2Root, "qualification_mod": r.QualificationMod, "qualification_profile": r.QualificationProfile, "formal_profile": accepted.ProfileRoot, "formal_profile_write_authorized": false, "production_activation_authorized": false}
	if err := atomicx.WriteJSON(recoveryJournal, journal); err != nil {
		return r, err
	}

	r.RealMO2WriteAttempted = true
	r.ModActivationAttempted = true
	owner := func(kind string) []byte {
		b, _ := json.Marshal(map[string]any{"schema_version": "modops.v450-activation-owner.v1", "version": buildinfo.Version, "transaction_id": txid, "artifact_kind": kind})
		return append(b, '\n')
	}
	runErr := func() error {
		if err := rec.mkdir(r.QualificationMod); err != nil {
			return err
		}
		if err := rec.create(filepath.Join(r.QualificationMod, ".modops-activation-owner.json"), owner("QUALIFICATION_MOD")); err != nil {
			return err
		}
		for _, d := range dirs {
			if samePathFold(d, r.QualificationMod) || samePathFold(d, r.QualificationProfile) || !within(r.QualificationMod, d) {
				continue
			}
			if err := rec.mkdir(d); err != nil {
				return err
			}
		}
		for _, e := range prep.Plan.Entries {
			src := filepath.Join(prep.StagingRoot, filepath.FromSlash(e.ArchivePath))
			b, err := os.ReadFile(src)
			if err != nil {
				return err
			}
			if int64(len(b)) != e.SizeBytes {
				return fmt.Errorf("staged payload size drift: %s", e.ArchivePath)
			}
			if err := rec.create(filepath.Join(r.QualificationMod, filepath.FromSlash(e.TargetPath)), b); err != nil {
				return err
			}
		}
		if err := rec.mkdir(r.QualificationProfile); err != nil {
			return err
		}
		if err := rec.create(filepath.Join(r.QualificationProfile, ".modops-activation-owner.json"), owner("QUALIFICATION_PROFILE")); err != nil {
			return err
		}
		for _, d := range dirs {
			if samePathFold(d, r.QualificationMod) || samePathFold(d, r.QualificationProfile) || !within(r.QualificationProfile, d) {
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
			if strings.EqualFold(filepath.ToSlash(rel), "modlist.txt") {
				b, err = enableDisposableModlist(b, accepted.QualificationModName)
				if err != nil {
					return err
				}
			}
			if err := rec.create(filepath.Join(r.QualificationProfile, filepath.FromSlash(rel)), b); err != nil {
				return err
			}
		}
		stats, err := inspectModlist(filepath.Join(r.QualificationProfile, "modlist.txt"), accepted.QualificationModName)
		if err != nil {
			return err
		}
		count, enabled, err := candidateState(filepath.Join(r.QualificationProfile, "modlist.txt"), accepted.QualificationModName)
		if err != nil {
			return err
		}
		r.DisposableModlistStats, r.DisposableModlistEntryCount, r.DisposableModlistEnabled = stats, count, enabled
		if len(stats.ParseProblems) != 0 || len(stats.DuplicateNames) != 0 || stats.EntryCount != accepted.Modlist.EntryCount+1 || stats.EnabledCount != accepted.Modlist.EnabledCount+1 || stats.DisabledCount != accepted.Modlist.DisabledCount || stats.ForeignCount != accepted.Modlist.ForeignCount || count != 1 || !enabled {
			return errors.New("disposable Profile activation serialization validation failed")
		}
		if absent(filepath.Join(r.QualificationMod, "Interface", "ModOpsSyntheticCanary.txt")) {
			return errors.New("qualification MOD payload marker missing")
		}
		if !absent(filepath.Join(r.QualificationProfile, "saves")) || !absent(filepath.Join(r.QualificationProfile, "_saves")) {
			return errors.New("qualification Profile copied a prohibited save directory")
		}
		r.QualificationValidationPassed = true
		return nil
	}()
	r.ObservedMO2Writes = rec.sortedObserved()
	r.ExactMO2WriteSetMatch = rec.complete()

	rollbackErr := rollbackQualificationOwned(txid, r.QualificationMod, r.QualificationProfile)
	if rollbackErr != nil {
		r.Problems = append(r.Problems, "rollback: "+rollbackErr.Error())
	}
	if runErr != nil {
		r.Problems = append(r.Problems, "transaction: "+runErr.Error())
	}
	r.QualificationModRemoved = absent(r.QualificationMod)
	r.QualificationProfileRemoved = absent(r.QualificationProfile)
	if err := os.Remove(recoveryJournal); err != nil && !os.IsNotExist(err) {
		r.Problems = append(r.Problems, "remove recovery journal: "+err.Error())
	}
	r.RecoveryJournalRemoved = absent(recoveryJournal)

	after, afterErr := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: accepted.GameRoot, MO2Root: accepted.MO2Root, ProfileName: accepted.ProfileName, ProfileRoot: accepted.ProfileRoot, ModsRoot: accepted.ModsRoot, OverwriteRoot: accepted.OverwriteRoot, Archive: prep})
	if afterErr != nil {
		r.Problems = append(r.Problems, "after target preflight: "+afterErr.Error())
	} else {
		r.FormalProfileUnchanged = after.FormalProfileSnapshot.Digest == accepted.BeforeTarget.FormalProfileSnapshot.Digest
		r.OverwriteUnchanged = after.OverwriteSnapshot.Digest == accepted.BeforeTarget.OverwriteSnapshot.Digest
		r.ModsInventoryUnchanged = after.ModsTopLevelInventory.Digest == accepted.BeforeTarget.ModsTopLevelInventory.Digest
	}
	curID, idErr := modarchive.CaptureIdentity(fixture)
	r.SourceArchiveIdentityStable = idErr == nil && sameConcreteIdentity(prep.IdentityBefore, curID)
	r.Passed = runErr == nil && rollbackErr == nil && r.TargetPreflightLockMatched && r.ArchiveContentLockMatched && r.InstallPlanLockMatched && r.LootBridgeIdentityMatched && r.ExactMO2WriteSetMatch && r.SourceArchiveIdentityStable && r.QualificationValidationPassed && r.QualificationModRemoved && r.QualificationProfileRemoved && r.RecoveryJournalRemoved && r.FormalProfileUnchanged && r.OverwriteUnchanged && r.ModsInventoryUnchanged && !r.FormalProfileWriteAttempted && !r.ProductionModActivationAuthorized && !r.LootCandidateSortExecuted && !r.LoadOrderApplied && !r.CloudCallsMade
	if r.Passed {
		r.TransactionResult = "PASS_ROLLED_BACK"
		return r, nil
	}
	if r.TransactionResult == "" {
		r.TransactionResult = "FAIL_CLOSED_ROLLED_BACK"
	}
	if runErr != nil {
		return r, runErr
	}
	if rollbackErr != nil {
		return r, rollbackErr
	}
	return r, errors.New("isolated activation qualification did not satisfy all acceptance gates")
}

func sameAcceptedTarget(cur modarchive.TargetPreflightReport, accepted modarchive.TargetPreflightReport) bool {
	return cur.Passed && accepted.Passed && samePathFold(cur.MO2Root, accepted.MO2Root) && samePathFold(cur.ProfileRoot, accepted.ProfileRoot) && cur.ModOrganizerExe.SizeBytes == accepted.ModOrganizerExe.SizeBytes && strings.EqualFold(cur.ModOrganizerExe.SHA256, accepted.ModOrganizerExe.SHA256) && cur.ModOrganizerIni.SizeBytes == accepted.ModOrganizerIni.SizeBytes && strings.EqualFold(cur.ModOrganizerIni.SHA256, accepted.ModOrganizerIni.SHA256) && cur.FormalProfileSnapshot.Digest == accepted.FormalProfileSnapshot.Digest && cur.OverwriteSnapshot.Digest == accepted.OverwriteSnapshot.Digest && cur.ModsTopLevelInventory.Digest == accepted.ModsTopLevelInventory.Digest && modarchive.SameContentIdentity(cur.Archive, accepted.Archive) && modarchive.SameInstallPlan(cur.InstallPlan, accepted.InstallPlan) && cur.ProcessInventory.Evaluated && len(cur.ProcessInventory.ActiveBlocked) == 0
}

func qualificationProfileFiles(root string, excluded []string) ([]string, error) {
	var out []string
	err := filepath.WalkDir(root, func(path string, d os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		if path == root {
			return nil
		}
		rel, err := filepath.Rel(root, path)
		if err != nil {
			return err
		}
		relSlash := filepath.ToSlash(rel)
		first := strings.Split(relSlash, "/")[0]
		if d.IsDir() {
			if containsFold(excluded, first) {
				return filepath.SkipDir
			}
			if _, _, err := filex.RequireDirectory(path); err != nil {
				return fmt.Errorf("unsafe qualification Profile directory %s: %w", relSlash, err)
			}
			return nil
		}
		if containsFold(excluded, first) {
			return nil
		}
		if d.Type()&os.ModeSymlink != 0 {
			return fmt.Errorf("symlink profile file prohibited: %s", relSlash)
		}
		clean, err := filex.ValidatePortableRelative(relSlash)
		if err != nil {
			return err
		}
		if _, _, err := filex.RequireRegular(path); err != nil {
			return err
		}
		out = append(out, clean)
		return nil
	})
	sort.Strings(out)
	if err != nil {
		return nil, err
	}
	required := map[string]bool{"modlist.txt": false, "plugins.txt": false, "loadorder.txt": false}
	for _, rel := range out {
		for k := range required {
			if strings.EqualFold(rel, k) {
				required[k] = true
			}
		}
	}
	for k, v := range required {
		if !v {
			return nil, fmt.Errorf("formal profile missing required clone file: %s", k)
		}
	}
	return out, nil
}

func qualificationWriteSet(mo2, modRoot, profileRoot string, plan modarchive.Plan, profileFiles []string) ([]string, []string, error) {
	dirSet := map[string]bool{modRoot: true, profileRoot: true}
	fileSet := map[string]bool{filepath.Join(modRoot, ".modops-activation-owner.json"): true, filepath.Join(profileRoot, ".modops-activation-owner.json"): true}
	addParents := func(root, path string) error {
		p := filepath.Dir(path)
		for !samePathFold(p, root) {
			if !within(root, p) {
				return errors.New("derived write parent escaped owned root")
			}
			dirSet[p] = true
			p = filepath.Dir(p)
		}
		return nil
	}
	for _, e := range plan.Entries {
		dst := filepath.Join(modRoot, filepath.FromSlash(e.TargetPath))
		if !within(modRoot, dst) {
			return nil, nil, errors.New("qualification MOD payload path escaped owned root")
		}
		fileSet[dst] = true
		if err := addParents(modRoot, dst); err != nil {
			return nil, nil, err
		}
	}
	for _, rel := range profileFiles {
		dst := filepath.Join(profileRoot, filepath.FromSlash(rel))
		if !within(profileRoot, dst) {
			return nil, nil, errors.New("qualification Profile clone path escaped owned root")
		}
		fileSet[dst] = true
		if err := addParents(profileRoot, dst); err != nil {
			return nil, nil, err
		}
	}
	dirs := keysByDepth(dirSet)
	files := sortedStringKeys(fileSet)
	for _, p := range append(append([]string(nil), dirs...), files...) {
		if !within(mo2, p) {
			return nil, nil, fmt.Errorf("allowed write escaped MO2 root: %s", p)
		}
	}
	return dirs, files, nil
}

type qualificationRecorder struct {
	mo2      string
	allowed  map[string]bool
	observed map[string]bool
}

func newQualificationRecorder(mo2 string, allowed []string) *qualificationRecorder {
	m := map[string]bool{}
	for _, p := range allowed {
		m[normPath(p)] = true
	}
	return &qualificationRecorder{mo2: mo2, allowed: m, observed: map[string]bool{}}
}
func (r *qualificationRecorder) mark(path string) error {
	if !within(r.mo2, path) {
		return errors.New("MO2 write escaped canonical root")
	}
	k := normPath(path)
	if !r.allowed[k] {
		return fmt.Errorf("MO2 write outside precomputed set: %s", path)
	}
	r.observed[k] = true
	return nil
}
func (r *qualificationRecorder) mkdir(path string) error {
	if err := r.mark(path); err != nil {
		return err
	}
	return os.Mkdir(path, 0o700)
}
func (r *qualificationRecorder) create(path string, data []byte) error {
	if err := r.mark(path); err != nil {
		return err
	}
	f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		return err
	}
	_, werr := f.Write(data)
	cerr := f.Close()
	if werr != nil || cerr != nil {
		_ = os.Remove(path)
		if werr != nil {
			return werr
		}
		return cerr
	}
	return nil
}
func (r *qualificationRecorder) complete() bool {
	if len(r.allowed) != len(r.observed) {
		return false
	}
	for k := range r.allowed {
		if !r.observed[k] {
			return false
		}
	}
	return true
}
func (r *qualificationRecorder) sortedObserved() []string {
	out := make([]string, 0, len(r.observed))
	for k := range r.observed {
		out = append(out, k)
	}
	sort.Strings(out)
	return out
}

func enableDisposableModlist(data []byte, name string) ([]byte, error) {
	text := strings.ReplaceAll(string(data), "\r\n", "\n")
	for _, line := range strings.Split(text, "\n") {
		t := strings.TrimSpace(strings.TrimPrefix(line, "\ufeff"))
		if len(t) >= 2 && (t[0] == '+' || t[0] == '-' || t[0] == '*') && strings.EqualFold(strings.TrimSpace(t[1:]), name) {
			return nil, errors.New("qualification MOD already present in disposable source modlist")
		}
	}
	lines := strings.Split(text, "\n")
	idx := 0
	for idx < len(lines) {
		t := strings.TrimSpace(strings.TrimPrefix(lines[idx], "\ufeff"))
		if t == "" || strings.HasPrefix(t, "#") {
			idx++
			continue
		}
		break
	}
	lines = append(lines, "")
	copy(lines[idx+1:], lines[idx:])
	lines[idx] = "+" + name
	return []byte(strings.Join(lines, "\r\n")), nil
}

func candidateState(path, name string) (int, bool, error) {
	b, err := os.ReadFile(path)
	if err != nil {
		return 0, false, err
	}
	count := 0
	enabled := false
	for _, line := range strings.Split(strings.ReplaceAll(string(b), "\r\n", "\n"), "\n") {
		t := strings.TrimSpace(strings.TrimPrefix(line, "\ufeff"))
		if len(t) < 2 || strings.HasPrefix(t, "#") {
			continue
		}
		if (t[0] == '+' || t[0] == '-' || t[0] == '*') && strings.EqualFold(strings.TrimSpace(t[1:]), name) {
			count++
			if t[0] == '+' {
				enabled = true
			}
		}
	}
	return count, enabled, nil
}

func rollbackQualificationOwned(txid, modRoot, profileRoot string) error {
	if err := removeOwnedRoot(profileRoot, txid, "QUALIFICATION_PROFILE"); err != nil {
		return err
	}
	return removeOwnedRoot(modRoot, txid, "QUALIFICATION_MOD")
}
func removeOwnedRoot(root, txid, kind string) error {
	if absent(root) {
		return nil
	}
	if err := filex.EnsureNoSymlinkComponents(root); err != nil {
		return fmt.Errorf("refusing rollback of unsafe qualification root: %w", err)
	}
	marker := filepath.Join(root, ".modops-activation-owner.json")
	if absent(marker) {
		// Safe only for a root created by the current transaction before its owner
		// marker could be committed: os.Remove succeeds only if the directory is empty.
		return os.Remove(root)
	}
	if _, err := filex.WalkRegularFiles(root); err != nil {
		return fmt.Errorf("refusing rollback of unsafe qualification tree: %w", err)
	}
	var m struct {
		SchemaVersion string `json:"schema_version"`
		Version       string `json:"version"`
		TransactionID string `json:"transaction_id"`
		ArtifactKind  string `json:"artifact_kind"`
	}
	if err := jsonx.ReadFile(marker, 64*1024, &m, true); err != nil {
		return err
	}
	if m.SchemaVersion != "modops.v450-activation-owner.v1" || m.Version != buildinfo.Version || m.TransactionID != txid || m.ArtifactKind != kind {
		return errors.New("refusing rollback: qualification ownership marker mismatch")
	}
	return os.RemoveAll(root)
}

func sameConcreteIdentity(a, b modarchive.Identity) bool {
	return samePathFold(a.Path, b.Path) && a.SizeBytes == b.SizeBytes && strings.EqualFold(a.SHA256, b.SHA256) && a.ModTimeUnixNano == b.ModTimeUnixNano && a.Stable && b.Stable
}
func within(root, path string) bool {
	ra, err := filepath.Abs(root)
	if err != nil {
		return false
	}
	pa, err := filepath.Abs(path)
	if err != nil {
		return false
	}
	rel, err := filepath.Rel(ra, pa)
	if err != nil {
		return false
	}
	return rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator))
}
func samePathFold(a, b string) bool {
	aa, _ := filepath.Abs(a)
	bb, _ := filepath.Abs(b)
	return strings.EqualFold(filepath.Clean(aa), filepath.Clean(bb))
}
func normPath(p string) string { a, _ := filepath.Abs(p); return strings.ToLower(filepath.Clean(a)) }
func absent(p string) bool     { _, err := os.Lstat(p); return os.IsNotExist(err) }
func containsFold(xs []string, s string) bool {
	for _, x := range xs {
		if strings.EqualFold(x, s) {
			return true
		}
	}
	return false
}
func sortedStringKeys(m map[string]bool) []string {
	out := make([]string, 0, len(m))
	for k := range m {
		out = append(out, k)
	}
	sort.Strings(out)
	return out
}
func keysByDepth(m map[string]bool) []string {
	out := sortedStringKeys(m)
	sort.Slice(out, func(i, j int) bool {
		di := strings.Count(filepath.Clean(out[i]), string(filepath.Separator))
		dj := strings.Count(filepath.Clean(out[j]), string(filepath.Separator))
		if di == dj {
			return out[i] < out[j]
		}
		return di < dj
	})
	return out
}

var _ = hashx.Bytes
