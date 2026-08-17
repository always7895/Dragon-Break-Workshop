package v450rc6acceptance

import (
	"archive/zip"
	"bufio"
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

type ArtifactLock struct {
	Filename, RelativePath string
	SizeBytes              int64  `json:"size_bytes"`
	SHA256                 string `json:"sha256"`
}

func (a *ArtifactLock) UnmarshalJSON(b []byte) error {
	type alias ArtifactLock
	var x struct {
		Filename     string `json:"filename"`
		RelativePath string `json:"relative_path"`
		SizeBytes    int64  `json:"size_bytes"`
		SHA256       string `json:"sha256"`
	}
	if err := json.Unmarshal(b, &x); err != nil {
		return err
	}
	a.Filename = x.Filename
	a.RelativePath = x.RelativePath
	a.SizeBytes = x.SizeBytes
	a.SHA256 = x.SHA256
	return nil
}

type ReleaseCheckpoint struct {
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
type Expected struct {
	ReportMember          string `json:"report_member"`
	ReportSHA256          string `json:"report_sha256"`
	Passed                bool   `json:"passed"`
	CandidateModName      string `json:"candidate_mod_name"`
	CurrentModlistSHA256  string `json:"current_modlist_sha256"`
	ProposedModlistSHA256 string `json:"proposed_modlist_sha256"`
	CurrentEntries        int    `json:"current_entries"`
	CurrentEnabled        int    `json:"current_enabled"`
	CurrentDisabled       int    `json:"current_disabled"`
	CurrentForeign        int    `json:"current_foreign"`
	ProposedEntries       int    `json:"proposed_entries"`
	RepositoryWriteCount  int    `json:"repository_write_count"`
	FormalWriteCount      int    `json:"formal_write_count"`
	MO2WriteCount         int    `json:"mo2_write_count"`
	FormalProfileSHA256   string `json:"formal_profile_sha256"`
	OverwriteSHA256       string `json:"overwrite_sha256"`
	ModsInventorySHA256   string `json:"mods_inventory_sha256"`
}
type Lock struct {
	SchemaVersion                              string            `json:"schema_version"`
	AcceptedCandidate                          string            `json:"accepted_candidate"`
	Classification                             string            `json:"classification"`
	Evidence                                   ArtifactLock      `json:"evidence"`
	ReleaseCheckpoint                          ReleaseCheckpoint `json:"release_checkpoint"`
	Expected                                   Expected          `json:"expected"`
	FormalCanaryProfileWriteAuthorized         bool              `json:"formal_canary_profile_write_authorized"`
	CandidateRepositoryCanaryInstallAuthorized bool              `json:"candidate_repository_canary_install_authorized"`
	ProductionModActivationAuthorized          bool              `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized                bool              `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized                   bool              `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                       bool              `json:"cloud_calls_authorized"`
}
type manifestEntry struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
	Size   int64  `json:"size"`
}
type artifactManifest struct {
	SchemaVersion string          `json:"schema_version"`
	Product       string          `json:"product"`
	Version       string          `json:"version"`
	Kind          string          `json:"kind"`
	Files         []manifestEntry `json:"files"`
}
type buildValidation struct {
	SchemaVersion string `json:"schema_version"`
	Version       string `json:"version"`
	Passed        bool   `json:"passed"`
	ChecksTotal   int    `json:"checks_total"`
	ChecksPassed  int    `json:"checks_passed"`
	ChecksFailed  int    `json:"checks_failed"`
	Artifacts     map[string]struct {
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
	CandidateModName               string `json:"candidate_mod_name"`
	CurrentModlistSHA256           string `json:"current_modlist_sha256"`
	ProposedModlistSHA256          string `json:"proposed_modlist_sha256"`
	ProspectiveMO2WriteCount       int    `json:"prospective_mo2_write_count"`
	ProtectedTargetsUnchanged      bool   `json:"protected_targets_unchanged"`
	ProductionActivationAuthorized bool   `json:"production_activation_authorized"`
}

func Verify(root string) (Result, activation.FormalActivationPreflightReport, error) {
	var lock Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc6-windows-acceptance-lock.json"), 1<<20, &lock, true); err != nil {
		return Result{}, activation.FormalActivationPreflightReport{}, err
	}
	if lock.SchemaVersion != "modops.v450-rc6-windows-acceptance-lock.v1" || lock.AcceptedCandidate != "0.2.0-preview.4.5.0.rc.6" || lock.Classification != "WINDOWS_FORMAL_PROFILE_ACTIVATION_PREFLIGHT_PASS" {
		return Result{}, activation.FormalActivationPreflightReport{}, errors.New("v4.5.0 RC6 acceptance lock identity mismatch")
	}
	if !lock.FormalCanaryProfileWriteAuthorized || !lock.CandidateRepositoryCanaryInstallAuthorized || lock.ProductionModActivationAuthorized || lock.LootCandidateSortAuthorized || lock.LoadOrderApplyAuthorized || lock.CloudCallsAuthorized {
		return Result{}, activation.FormalActivationPreflightReport{}, errors.New("v4.5.0 RC6 acceptance capability boundary mismatch")
	}
	ep, ei, eh, err := verifyLocal(root, lock.Evidence.RelativePath, lock.Evidence.Filename, lock.Evidence.SizeBytes, lock.Evidence.SHA256)
	if err != nil {
		return Result{}, activation.FormalActivationPreflightReport{}, fmt.Errorf("RC6 evidence: %w", err)
	}
	content, err := readEvidence(ep)
	if err != nil {
		return Result{}, activation.FormalActivationPreflightReport{}, err
	}
	required := []string{"ARTIFACT-MANIFEST.json", "formal-profile-activation-preflight.json", "formal-profile-activation-preflight.md", "current-target-recheck.json", "accepted-rc3-target-preflight.json", "accepted-rc5-windows-acceptance.json", "install-plan.json", "loot-bridge-lock.json"}
	for _, n := range required {
		if _, ok := content[n]; !ok {
			return Result{}, activation.FormalActivationPreflightReport{}, fmt.Errorf("missing RC6 evidence member: %s", n)
		}
	}
	var mf artifactManifest
	if err := json.Unmarshal(content["ARTIFACT-MANIFEST.json"], &mf); err != nil {
		return Result{}, activation.FormalActivationPreflightReport{}, err
	}
	if mf.SchemaVersion != "modops.artifact-manifest.v4.2.0" || mf.Product != "Skyrim ModOps TW v4.5.0 RC6 Formal Profile Activation Preflight + Transaction Candidate" || mf.Version != lock.AcceptedCandidate || mf.Kind != "V450_RC6_FORMAL_PROFILE_ACTIVATION_PREFLIGHT" || len(content) != 8 || len(mf.Files) != 7 {
		return Result{}, activation.FormalActivationPreflightReport{}, errors.New("RC6 artifact manifest identity/count mismatch")
	}
	seen := map[string]bool{}
	for _, e := range mf.Files {
		k := strings.ToLower(e.Path)
		if seen[k] {
			return Result{}, activation.FormalActivationPreflightReport{}, errors.New("duplicate RC6 manifest path")
		}
		seen[k] = true
		b, ok := content[e.Path]
		if !ok || int64(len(b)) != e.Size || !strings.EqualFold(hashx.Bytes(b), e.SHA256) {
			return Result{}, activation.FormalActivationPreflightReport{}, fmt.Errorf("RC6 manifest payload mismatch: %s", e.Path)
		}
	}
	rb := content[lock.Expected.ReportMember]
	if !strings.EqualFold(hashx.Bytes(rb), lock.Expected.ReportSHA256) {
		return Result{}, activation.FormalActivationPreflightReport{}, errors.New("RC6 report SHA mismatch")
	}
	var r activation.FormalActivationPreflightReport
	if err := json.Unmarshal(rb, &r); err != nil {
		return Result{}, activation.FormalActivationPreflightReport{}, err
	}
	e := lock.Expected
	if r.SchemaVersion != "modops.v450-formal-profile-activation-preflight.v1" || r.Version != lock.AcceptedCandidate || r.Phase != "FORMAL_PROFILE_ACTIVATION_PREFLIGHT" || r.Passed != e.Passed || !r.Passed || !r.CurrentTargetRecheckPassed || !r.AcceptedRC3TargetIdentityMatched || !r.CurrentModlistCanonical || !r.ProposedModlistExactOneEntryDelta || !r.ExistingEntryOrderAndStatePreserved || !r.CandidateInsertionContractMatched || !r.SerializationLockMatched || !r.PackageLocalArchiveOnly || !r.SourceArchiveIdentityStable || !r.InstallPlanLockMatched || !r.PluginFreeSyntheticCandidate || r.AssetConflictCount != 0 || !r.ProspectivePathsWithinSafetyBound || !r.RecoveryArtifactsOutsideMO2 || !r.ProtectedTargetsUnchanged || !r.ProcessInventoryEvaluated || r.BlockedProcessesActive != 0 {
		return Result{}, activation.FormalActivationPreflightReport{}, errors.New("RC6 accepted report semantic gate mismatch")
	}
	if r.CandidateModName != e.CandidateModName || !strings.EqualFold(r.CurrentModlistSHA256, e.CurrentModlistSHA256) || !strings.EqualFold(r.ProposedModlistSHA256, e.ProposedModlistSHA256) || r.CurrentModlistEntries != e.CurrentEntries || r.CurrentModlistEnabled != e.CurrentEnabled || r.CurrentModlistDisabled != e.CurrentDisabled || r.CurrentModlistForeign != e.CurrentForeign || r.ProposedModlistEntries != e.ProposedEntries || r.ProspectiveRepositoryWriteSetCount != e.RepositoryWriteCount || r.ProspectiveFormalWriteSetCount != e.FormalWriteCount || r.ProspectiveMO2WriteSetCount != e.MO2WriteCount {
		return Result{}, activation.FormalActivationPreflightReport{}, errors.New("RC6 accepted candidate/write-set mismatch")
	}
	if !strings.EqualFold(r.BeforeFormalProfileSHA256, e.FormalProfileSHA256) || !strings.EqualFold(r.AfterFormalProfileSHA256, e.FormalProfileSHA256) || !strings.EqualFold(r.BeforeOverwriteSHA256, e.OverwriteSHA256) || !strings.EqualFold(r.AfterOverwriteSHA256, e.OverwriteSHA256) || !strings.EqualFold(r.BeforeModsInventorySHA256, e.ModsInventorySHA256) || !strings.EqualFold(r.AfterModsInventorySHA256, e.ModsInventorySHA256) {
		return Result{}, activation.FormalActivationPreflightReport{}, errors.New("RC6 protected target digest mismatch")
	}
	if r.CandidateRepositoryInstallAuthorized || r.FormalProfileWriteAuthorized || r.ProductionModActivationAuthorized || r.FormalWriteTransactionAvailable || r.LootCandidateSortAuthorized || r.LootCandidateSortExecuted || r.LoadOrderApplyAuthorized || r.LoadOrderApplied || r.RealMO2WriteAttempted || r.CandidateRepositoryWriteAttempted || r.FormalProfileWriteAttempted || r.ModActivationAttempted || r.CloudCallsMade {
		return Result{}, activation.FormalActivationPreflightReport{}, errors.New("RC6 accepted report violated read-only boundary")
	}
	bvOK, fsOK := verifyCheckpoint(root, lock)
	if !bvOK || !fsOK {
		return Result{}, activation.FormalActivationPreflightReport{}, errors.New("RC6 release checkpoint mismatch")
	}
	out := Result{Passed: true, Classification: lock.Classification, AcceptedCandidate: lock.AcceptedCandidate, EvidenceSHA256: strings.ToUpper(eh.SHA256), EvidenceSizeBytes: ei.Size(), ManifestFilesVerified: len(mf.Files), BuildCheckpointVerified: bvOK, FinalSumsVerified: fsOK, CandidateModName: r.CandidateModName, CurrentModlistSHA256: r.CurrentModlistSHA256, ProposedModlistSHA256: r.ProposedModlistSHA256, ProspectiveMO2WriteCount: r.ProspectiveMO2WriteSetCount, ProtectedTargetsUnchanged: true, ProductionActivationAuthorized: false}
	return out, r, nil
}

func verifyCheckpoint(root string, l Lock) (bool, bool) {
	bp, _, _, err := verifyLocal(root, l.ReleaseCheckpoint.BuildValidationRelativePath, filepath.Base(l.ReleaseCheckpoint.BuildValidationRelativePath), l.ReleaseCheckpoint.BuildValidationSizeBytes, l.ReleaseCheckpoint.BuildValidationSHA256)
	if err != nil {
		return false, false
	}
	data, err := jsonx.ReadFileBytes(bp, 16<<20)
	if err != nil {
		return false, false
	}
	if err := jsonx.ValidateUniqueObjectKeys(data, true); err != nil {
		return false, false
	}
	var b buildValidation
	if err := json.Unmarshal(data, &b); err != nil {
		return false, false
	}
	bv := b.Version == l.AcceptedCandidate && b.Passed && b.ChecksTotal == 86 && b.ChecksPassed == 86 && b.ChecksFailed == 0 && !b.WindowsTarget.WindowsTargetAcceptanceClaimed && b.Executable.SizeBytes == l.ReleaseCheckpoint.ExecutableSizeBytes && strings.EqualFold(b.Executable.SHA256, l.ReleaseCheckpoint.ExecutableSHA256)
	for k, sz := range map[string]int64{"delivery": l.ReleaseCheckpoint.DeliverySizeBytes, "win64": l.ReleaseCheckpoint.Win64SizeBytes, "source": l.ReleaseCheckpoint.SourceSizeBytes} {
		a, ok := b.Artifacts[k]
		if !ok || a.SizeBytes != sz {
			bv = false
		}
	}
	sp, _, _, err := verifyLocal(root, l.ReleaseCheckpoint.FinalSumsRelativePath, filepath.Base(l.ReleaseCheckpoint.FinalSumsRelativePath), l.ReleaseCheckpoint.FinalSumsSizeBytes, l.ReleaseCheckpoint.FinalSumsSHA256)
	if err != nil {
		return bv, false
	}
	f, err := os.Open(sp)
	if err != nil {
		return bv, false
	}
	defer f.Close()
	want := map[string]string{"Skyrim-ModOps-TW-v0.2.0-preview.4.5.0.rc.6-Desktop-test-Delivery.zip": l.ReleaseCheckpoint.DeliverySHA256, "Skyrim-ModOps-TW-v0.2.0-preview.4.5.0.rc.6-Formal-Profile-Activation-Preflight-Transaction-Candidate-Win64.zip": l.ReleaseCheckpoint.Win64SHA256, "Skyrim-ModOps-TW-v0.2.0-preview.4.5.0.rc.6-Formal-Profile-Activation-Preflight-Transaction-Candidate-Source.zip": l.ReleaseCheckpoint.SourceSHA256}
	sc := bufio.NewScanner(f)
	found := map[string]bool{}
	for sc.Scan() {
		parts := strings.SplitN(sc.Text(), "  ", 2)
		if len(parts) == 2 {
			if h, ok := want[parts[1]]; ok && strings.EqualFold(parts[0], h) {
				found[parts[1]] = true
			}
		}
	}
	if sc.Err() != nil {
		return bv, false
	}
	fs := len(found) == len(want)
	return bv, fs
}
func verifyLocal(root, rel, filename string, size int64, sha string) (string, os.FileInfo, hashx.StableFileResult, error) {
	clean := filepath.ToSlash(filepath.Clean(rel))
	if filepath.IsAbs(rel) || strings.Contains(clean, "../") || filepath.Base(rel) != filename {
		return "", nil, hashx.StableFileResult{}, errors.New("path not package-local")
	}
	p := filepath.Join(root, filepath.FromSlash(clean))
	i, err := os.Stat(p)
	if err != nil {
		return "", nil, hashx.StableFileResult{}, err
	}
	if !i.Mode().IsRegular() || i.Size() != size {
		return "", nil, hashx.StableFileResult{}, errors.New("size/type mismatch")
	}
	h, err := hashx.FileStable(p, 3)
	if err != nil {
		return "", nil, hashx.StableFileResult{}, err
	}
	if !strings.EqualFold(h.SHA256, sha) {
		return "", nil, hashx.StableFileResult{}, errors.New("SHA-256 mismatch")
	}
	return p, i, h, nil
}
func readEvidence(path string) (map[string][]byte, error) {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return nil, err
	}
	defer zr.Close()
	m := map[string][]byte{}
	seen := map[string]bool{}
	for _, f := range zr.File {
		if f.FileInfo().IsDir() {
			continue
		}
		n := filepath.ToSlash(f.Name)
		if strings.Contains(n, "../") || strings.HasPrefix(n, "/") || strings.Contains(n, ":") {
			return nil, fmt.Errorf("unsafe member: %s", n)
		}
		k := strings.ToLower(n)
		if seen[k] {
			return nil, fmt.Errorf("duplicate member: %s", n)
		}
		seen[k] = true
		if f.UncompressedSize64 > maxEvidenceMemberBytes {
			return nil, fmt.Errorf("oversized member: %s", n)
		}
		rc, e := f.Open()
		if e != nil {
			return nil, e
		}
		b, e := io.ReadAll(io.LimitReader(rc, maxEvidenceMemberBytes+1))
		ce := rc.Close()
		if e != nil {
			return nil, e
		}
		if ce != nil {
			return nil, ce
		}
		if len(b) > maxEvidenceMemberBytes {
			return nil, fmt.Errorf("oversized member: %s", n)
		}
		m[n] = b
	}
	return m, nil
}
