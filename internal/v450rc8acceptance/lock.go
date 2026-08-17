package v450rc8acceptance

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/activation"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const maxEvidenceMemberBytes = 16 * 1024 * 1024

type artifactLock struct {
	Filename     string `json:"filename"`
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
}
type releaseCheckpoint struct {
	BuildValidationRelativePath string `json:"build_validation_relative_path"`
	BuildValidationSizeBytes    int64  `json:"build_validation_size_bytes"`
	BuildValidationSHA256       string `json:"build_validation_sha256"`
	FinalSumsRelativePath       string `json:"final_sums_relative_path"`
	FinalSumsSizeBytes          int64  `json:"final_sums_size_bytes"`
	FinalSumsSHA256             string `json:"final_sums_sha256"`
	DeliverySizeBytes           int64  `json:"delivery_size_bytes"`
	DeliverySHA256              string `json:"delivery_sha256"`
	Win64SizeBytes              int64  `json:"win64_size_bytes"`
	Win64SHA256                 string `json:"win64_sha256"`
	SourceSizeBytes             int64  `json:"source_size_bytes"`
	SourceSHA256                string `json:"source_sha256"`
	ExecutableSizeBytes         int64  `json:"executable_size_bytes"`
	ExecutableSHA256            string `json:"executable_sha256"`
	BuildChecks                 string `json:"build_checks"`
	WindowsTargetWasPending     bool   `json:"windows_target_was_pending_at_build_time"`
}
type expected struct {
	ReportMember          string `json:"report_member"`
	ReportSHA256          string `json:"report_sha256"`
	Passed                bool   `json:"passed"`
	TransactionID         string `json:"transaction_id"`
	CandidateModName      string `json:"candidate_mod_name"`
	CurrentModlistSHA256  string `json:"current_modlist_sha256"`
	ProposedModlistSHA256 string `json:"proposed_modlist_sha256"`
	CandidateEntryCount   int    `json:"candidate_entry_count"`
	CandidateEnabled      bool   `json:"candidate_enabled"`
	FormalProfileSHA256   string `json:"formal_profile_sha256"`
	OverwriteSHA256       string `json:"overwrite_sha256"`
	ModsInventorySHA256   string `json:"mods_inventory_sha256"`
	MO2WriteCount         int    `json:"mo2_write_count"`
}
type lock struct {
	SchemaVersion                                  string            `json:"schema_version"`
	AcceptedCandidate                              string            `json:"accepted_candidate"`
	Classification                                 string            `json:"classification"`
	Evidence                                       artifactLock      `json:"evidence"`
	ReleaseCheckpoint                              releaseCheckpoint `json:"release_checkpoint"`
	Expected                                       expected          `json:"expected"`
	FormalFailureInjectionAuthorized               bool              `json:"formal_failure_injection_authorized"`
	FormalRecoveryQualificationAuthorized          bool              `json:"formal_recovery_qualification_authorized"`
	ProductionCandidateRepositoryInstallAuthorized bool              `json:"production_candidate_repository_install_authorized"`
	ProductionFormalProfileWriteAuthorized         bool              `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized              bool              `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized                    bool              `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized                       bool              `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                           bool              `json:"cloud_calls_authorized"`
}
type manifestEntry struct {
	Path, SHA256 string
	Size         int64 `json:"size"`
}
type artifactManifest struct {
	SchemaVersion string `json:"schema_version"`
	Product       string `json:"product"`
	Version       string `json:"version"`
	Kind          string `json:"kind"`
	Files         []struct {
		Path   string `json:"path"`
		SHA256 string `json:"sha256"`
		Size   int64  `json:"size"`
	} `json:"files"`
}
type buildValidation struct {
	Version      string `json:"version"`
	Passed       bool   `json:"passed"`
	ChecksTotal  int    `json:"checks_total"`
	ChecksPassed int    `json:"checks_passed"`
	ChecksFailed int    `json:"checks_failed"`
	Artifacts    map[string]struct {
		Filename  string `json:"filename"`
		SizeBytes int64  `json:"size_bytes"`
		SHA256    string `json:"sha256"`
	} `json:"artifacts"`
	Executable struct {
		SizeBytes int64  `json:"size_bytes"`
		SHA256    string `json:"sha256"`
	} `json:"executable"`
	WindowsTarget struct {
		WindowsTargetAcceptanceClaimed bool `json:"windows_target_acceptance_claimed"`
	} `json:"windows_target"`
}
type Result struct {
	Passed                         bool   `json:"passed"`
	Classification                 string `json:"classification"`
	AcceptedCandidate              string `json:"accepted_candidate"`
	EvidenceSHA256                 string `json:"evidence_sha256"`
	EvidenceSizeBytes              int64  `json:"evidence_size_bytes"`
	ManifestFilesVerified          int    `json:"manifest_files_verified"`
	BuildCheckpointVerified        bool   `json:"build_checkpoint_verified"`
	FinalSumsVerified              bool   `json:"final_sums_verified"`
	TransactionID                  string `json:"transaction_id"`
	CurrentModlistSHA256           string `json:"current_modlist_sha256"`
	ProposedModlistSHA256          string `json:"proposed_modlist_sha256"`
	ProtectedTargetsUnchanged      bool   `json:"protected_targets_unchanged"`
	ProductionActivationAuthorized bool   `json:"production_activation_authorized"`
}

func Verify(root string) (Result, activation.FormalActivationCanaryReport, error) {
	var l lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc8-windows-acceptance-lock.json"), 1<<20, &l, true); err != nil {
		return Result{}, activation.FormalActivationCanaryReport{}, err
	}
	if l.SchemaVersion != "modops.v450-rc8-windows-acceptance-lock.v1" || l.AcceptedCandidate != "0.2.0-preview.4.5.0.rc.8" || l.Classification != "WINDOWS_FORMAL_PROFILE_ACTIVATION_CANARY_PASS_ROLLED_BACK" {
		return Result{}, activation.FormalActivationCanaryReport{}, errors.New("RC8 acceptance lock identity mismatch")
	}
	if !l.FormalFailureInjectionAuthorized || !l.FormalRecoveryQualificationAuthorized || l.ProductionCandidateRepositoryInstallAuthorized || l.ProductionFormalProfileWriteAuthorized || l.ProductionModActivationAuthorized || l.LootCandidateSortAuthorized || l.LoadOrderApplyAuthorized || l.CloudCallsAuthorized {
		return Result{}, activation.FormalActivationCanaryReport{}, errors.New("RC8 acceptance capability boundary mismatch")
	}
	ep, info, h, err := verifyLocal(root, l.Evidence.RelativePath, l.Evidence.Filename, l.Evidence.SizeBytes, l.Evidence.SHA256)
	if err != nil {
		return Result{}, activation.FormalActivationCanaryReport{}, err
	}
	content, err := readEvidence(ep)
	if err != nil {
		return Result{}, activation.FormalActivationCanaryReport{}, err
	}
	required := []string{"ARTIFACT-MANIFEST.json", "accepted-rc6-formal-activation-preflight.json", "accepted-rc6-windows-acceptance.json", "formal-profile-activation-canary.json", "formal-profile-activation-canary.md", "install-plan.json", "loot-bridge-lock.json"}
	for _, n := range required {
		if _, ok := content[n]; !ok {
			return Result{}, activation.FormalActivationCanaryReport{}, fmt.Errorf("missing RC8 evidence member: %s", n)
		}
	}
	if len(content) != 7 {
		return Result{}, activation.FormalActivationCanaryReport{}, errors.New("RC8 evidence physical-file count mismatch")
	}
	var mf artifactManifest
	if err := json.Unmarshal(content["ARTIFACT-MANIFEST.json"], &mf); err != nil {
		return Result{}, activation.FormalActivationCanaryReport{}, err
	}
	if mf.SchemaVersion != "modops.artifact-manifest.v4.2.0" || mf.Product != "Skyrim ModOps TW v4.5.0 RC8 Formal Profile Activation Canary Rel-Contract Fix + Mandatory Rollback" || mf.Version != l.AcceptedCandidate || mf.Kind != "V450_RC8_FORMAL_PROFILE_ACTIVATION_CANARY" || len(mf.Files) != 6 {
		return Result{}, activation.FormalActivationCanaryReport{}, errors.New("RC8 artifact manifest identity/count mismatch")
	}
	seen := map[string]bool{}
	for _, e := range mf.Files {
		k := strings.ToLower(e.Path)
		if seen[k] {
			return Result{}, activation.FormalActivationCanaryReport{}, errors.New("duplicate RC8 manifest path")
		}
		seen[k] = true
		b, ok := content[e.Path]
		if !ok || int64(len(b)) != e.Size || !strings.EqualFold(hashx.Bytes(b), e.SHA256) {
			return Result{}, activation.FormalActivationCanaryReport{}, fmt.Errorf("RC8 manifest payload mismatch: %s", e.Path)
		}
	}
	rb := content[l.Expected.ReportMember]
	if !strings.EqualFold(hashx.Bytes(rb), l.Expected.ReportSHA256) {
		return Result{}, activation.FormalActivationCanaryReport{}, errors.New("RC8 report SHA mismatch")
	}
	var r activation.FormalActivationCanaryReport
	if err := json.Unmarshal(rb, &r); err != nil {
		return Result{}, activation.FormalActivationCanaryReport{}, err
	}
	e := l.Expected
	if r.SchemaVersion != "modops.v450-formal-activation-canary.v1" || r.Version != l.AcceptedCandidate || r.Phase != "FORMAL_PROFILE_ACTIVATION_CANARY_TRANSACTION" || r.Passed != e.Passed || !r.Passed || r.TransactionID != e.TransactionID || r.CandidateModName != e.CandidateModName || !strings.EqualFold(r.CurrentModlistSHA256, e.CurrentModlistSHA256) || !strings.EqualFold(r.ProposedModlistSHA256, e.ProposedModlistSHA256) || !strings.EqualFold(r.ActiveModlistSHA256, e.ProposedModlistSHA256) || !strings.EqualFold(r.RestoredModlistSHA256, e.CurrentModlistSHA256) || r.CandidateEntryCountDuringTransaction != e.CandidateEntryCount || r.CandidateEnabledDuringTransaction != e.CandidateEnabled || !r.ExistingEntriesPreservedDuringCanary || !r.CandidatePayloadValidated || r.PluginCandidateCount != 0 || r.AssetConflictCount != 0 || len(r.AllowedMO2Writes) != e.MO2WriteCount || len(r.ObservedMO2Writes) != e.MO2WriteCount || !r.ExactMO2WriteSetMatch {
		return Result{}, activation.FormalActivationCanaryReport{}, errors.New("RC8 accepted canary semantic mismatch")
	}
	if !strings.EqualFold(r.BeforeFormalProfileSHA256, e.FormalProfileSHA256) || !strings.EqualFold(r.AfterFormalProfileSHA256, e.FormalProfileSHA256) || !strings.EqualFold(r.BeforeOverwriteSHA256, e.OverwriteSHA256) || !strings.EqualFold(r.AfterOverwriteSHA256, e.OverwriteSHA256) || !strings.EqualFold(r.BeforeModsInventorySHA256, e.ModsInventorySHA256) || !strings.EqualFold(r.AfterModsInventorySHA256, e.ModsInventorySHA256) || !r.FormalProfileUnchangedAfterRollback || !r.OverwriteUnchanged || !r.ModsInventoryUnchangedAfterRollback || !r.CandidateModRemoved || !r.FormalTempRemoved || !r.RecoveryJournalRemoved || !r.BackupRemoved || !r.SourceArchiveIdentityStable {
		return Result{}, activation.FormalActivationCanaryReport{}, errors.New("RC8 accepted rollback/protected-target mismatch")
	}
	if !r.RealMO2WriteAttempted || !r.CandidateRepositoryWriteAttempted || !r.FormalProfileWriteAttempted || !r.ModActivationAttempted || r.RealMO2WriteScope != "FORMAL_ACTIVATION_CANARY_CANDIDATE_REPOSITORY_AND_EXACT_MODLIST_ONLY" || r.FormalProfileWriteScope != "FORMAL_PROFILE_MODLIST_ONLY_MANDATORY_ROLLBACK" || r.ModActivationScope != "FORMAL_PROFILE_CANARY_ONLY_MANDATORY_ROLLBACK" || r.ProductionCandidateInstallAuthorized || r.ProductionFormalProfileWriteAuthorized || r.ProductionModActivationAuthorized || r.LootCandidateSortExecuted || r.LoadOrderApplied || r.CloudCallsMade {
		return Result{}, activation.FormalActivationCanaryReport{}, errors.New("RC8 accepted write/capability boundary mismatch")
	}
	buildOK, sumsOK, err := verifyRelease(root, l.ReleaseCheckpoint)
	if err != nil {
		return Result{}, activation.FormalActivationCanaryReport{}, err
	}
	out := Result{Passed: true, Classification: l.Classification, AcceptedCandidate: l.AcceptedCandidate, EvidenceSHA256: strings.ToUpper(h.SHA256), EvidenceSizeBytes: info.Size(), ManifestFilesVerified: len(mf.Files), BuildCheckpointVerified: buildOK, FinalSumsVerified: sumsOK, TransactionID: r.TransactionID, CurrentModlistSHA256: r.CurrentModlistSHA256, ProposedModlistSHA256: r.ProposedModlistSHA256, ProtectedTargetsUnchanged: true, ProductionActivationAuthorized: false}
	return out, r, nil
}

func verifyRelease(root string, c releaseCheckpoint) (bool, bool, error) {
	bp, _, _, err := verifyLocal(root, c.BuildValidationRelativePath, filepath.Base(c.BuildValidationRelativePath), c.BuildValidationSizeBytes, c.BuildValidationSHA256)
	if err != nil {
		return false, false, err
	}
	var b buildValidation
	bb, err := os.ReadFile(bp)
	if err != nil {
		return false, false, err
	}
	if err := jsonx.ValidateUniqueObjectKeys(bb, true); err != nil {
		return false, false, err
	}
	if err := json.Unmarshal(bb, &b); err != nil {
		return false, false, err
	}
	if b.Version != "0.2.0-preview.4.5.0.rc.8" || !b.Passed || b.ChecksTotal != 71 || b.ChecksPassed != 71 || b.ChecksFailed != 0 || b.WindowsTarget.WindowsTargetAcceptanceClaimed || b.Executable.SizeBytes != c.ExecutableSizeBytes || !strings.EqualFold(b.Executable.SHA256, c.ExecutableSHA256) {
		return false, false, errors.New("RC8 build checkpoint mismatch")
	}
	for key, want := range map[string]struct {
		size int64
		sha  string
	}{"delivery": {c.DeliverySizeBytes, c.DeliverySHA256}, "win64": {c.Win64SizeBytes, c.Win64SHA256}, "source": {c.SourceSizeBytes, c.SourceSHA256}} {
		a, ok := b.Artifacts[key]
		if !ok || a.SizeBytes != want.size || !strings.EqualFold(a.SHA256, want.sha) {
			return false, false, fmt.Errorf("RC8 build artifact mismatch: %s", key)
		}
	}
	sp, _, _, err := verifyLocal(root, c.FinalSumsRelativePath, filepath.Base(c.FinalSumsRelativePath), c.FinalSumsSizeBytes, c.FinalSumsSHA256)
	if err != nil {
		return false, false, err
	}
	sb, err := os.ReadFile(sp)
	if err != nil {
		return false, false, err
	}
	s := strings.ToUpper(string(sb))
	for _, needle := range []string{c.DeliverySHA256, c.Win64SHA256, c.SourceSHA256, c.BuildValidationSHA256} {
		if !strings.Contains(s, strings.ToUpper(needle)) {
			return false, false, errors.New("RC8 final sums missing pinned artifact")
		}
	}
	return true, true, nil
}

func verifyLocal(root, rel, filename string, size int64, sha string) (string, os.FileInfo, hashx.StableFileResult, error) {
	clean := filepath.Clean(rel)
	slash := filepath.ToSlash(clean)
	if filepath.IsAbs(rel) || slash == ".." || strings.HasPrefix(slash, "../") || filepath.Base(clean) != filename {
		return "", nil, hashx.StableFileResult{}, errors.New("RC8 lock path not package-local")
	}
	p := filepath.Join(root, clean)
	info, err := os.Lstat(p)
	if err != nil {
		return "", nil, hashx.StableFileResult{}, err
	}
	if !info.Mode().IsRegular() || info.Mode()&os.ModeSymlink != 0 || info.Size() != size {
		return "", nil, hashx.StableFileResult{}, errors.New("RC8 locked file type/size mismatch")
	}
	h, err := hashx.FileStable(p, 3)
	if err != nil {
		return "", nil, hashx.StableFileResult{}, err
	}
	if !strings.EqualFold(h.SHA256, sha) {
		return "", nil, hashx.StableFileResult{}, errors.New("RC8 locked file SHA mismatch")
	}
	return p, info, h, nil
}
func readEvidence(p string) (map[string][]byte, error) {
	z, err := zip.OpenReader(p)
	if err != nil {
		return nil, err
	}
	defer z.Close()
	out := map[string][]byte{}
	for _, f := range z.File {
		if f.FileInfo().IsDir() {
			continue
		}
		n := filepath.ToSlash(filepath.Clean(f.Name))
		if n != f.Name || strings.HasPrefix(n, "../") || strings.Contains(n, "/") || f.UncompressedSize64 > maxEvidenceMemberBytes {
			return nil, errors.New("unsafe RC8 evidence member")
		}
		k := strings.ToLower(n)
		for x := range out {
			if strings.ToLower(x) == k {
				return nil, errors.New("duplicate RC8 evidence member")
			}
		}
		r, err := f.Open()
		if err != nil {
			return nil, err
		}
		b, err := io.ReadAll(io.LimitReader(r, maxEvidenceMemberBytes+1))
		_ = r.Close()
		if err != nil {
			return nil, err
		}
		if len(b) > maxEvidenceMemberBytes {
			return nil, errors.New("RC8 evidence member too large")
		}
		out[n] = b
	}
	return out, nil
}
