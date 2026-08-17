package v450rc7failure

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const maxEvidenceMemberBytes = 2 * 1024 * 1024

type ArtifactLock struct {
	Filename     string `json:"filename"`
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
}

type Lock struct {
	SchemaVersion                     string       `json:"schema_version"`
	FailedCandidate                   string       `json:"failed_candidate"`
	Classification                    string       `json:"classification"`
	Evidence                          ArtifactLock `json:"evidence"`
	ExpectedReportMember              string       `json:"expected_report_member"`
	ExpectedReportSHA256              string       `json:"expected_report_sha256"`
	ExpectedManifestPayloads          int          `json:"expected_manifest_payloads"`
	ExpectedTransactionID             string       `json:"expected_transaction_id"`
	CandidateRepositoryWriteAttempted bool         `json:"candidate_repository_write_attempted"`
	FormalProfileWriteAttempted       bool         `json:"formal_profile_write_attempted"`
	ModActivationAttempted            bool         `json:"mod_activation_attempted"`
	SourceArchiveIdentityStable       bool         `json:"source_archive_identity_stable"`
	TargetPreflightLockMatched        bool         `json:"target_preflight_lock_matched"`
	ArchiveContentLockMatched         bool         `json:"archive_content_lock_matched"`
	InstallPlanLockMatched            bool         `json:"install_plan_lock_matched"`
	LootBridgeIdentityMatched         bool         `json:"loot_bridge_identity_matched"`
	RC7RerunProhibited                bool         `json:"rc7_rerun_prohibited"`
}

type manifestEntry struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
	Size   int64  `json:"size"`
}
type artifactManifest struct {
	Files []manifestEntry `json:"files"`
}

type report struct {
	Version                           string `json:"version"`
	Passed                            bool   `json:"passed"`
	TransactionID                     string `json:"transaction_id"`
	RC6AcceptanceParentLocked         bool   `json:"rc6_acceptance_parent_locked"`
	TargetPreflightLockMatched        bool   `json:"target_preflight_lock_matched"`
	ArchiveContentLockMatched         bool   `json:"archive_content_lock_matched"`
	InstallPlanLockMatched            bool   `json:"install_plan_lock_matched"`
	LootBridgeIdentityMatched         bool   `json:"loot_bridge_identity_matched"`
	ActiveModlistSHA256               string `json:"active_modlist_sha256"`
	RestoredModlistSHA256             string `json:"restored_modlist_sha256"`
	CandidateEntryCount               int    `json:"candidate_entry_count_during_transaction"`
	ExactMO2WriteSetMatch             bool   `json:"exact_mo2_write_set_match"`
	SourceArchiveIdentityStable       bool   `json:"source_archive_identity_stable"`
	RealMO2WriteAttempted             bool   `json:"real_mo2_write_attempted"`
	CandidateRepositoryWriteAttempted bool   `json:"candidate_repository_write_attempted"`
	FormalProfileWriteAttempted       bool   `json:"formal_profile_write_attempted"`
	ModActivationAttempted            bool   `json:"mod_activation_attempted"`
	CloudCallsMade                    bool   `json:"cloud_calls_made"`
}

type Result struct {
	Passed                              bool   `json:"passed"`
	Classification                      string `json:"classification"`
	EvidenceSHA256                      string `json:"evidence_sha256"`
	EvidenceSizeBytes                   int64  `json:"evidence_size_bytes"`
	ReportSHA256                        string `json:"report_sha256"`
	TransactionID                       string `json:"transaction_id"`
	FailedAfterCandidateRepositoryWrite bool   `json:"failed_after_candidate_repository_write"`
	FailedBeforeFormalProfileWrite      bool   `json:"failed_before_formal_profile_write"`
	RC7RerunProhibited                  bool   `json:"rc7_rerun_prohibited"`
}

func Verify(root string) (Result, error) {
	var lock Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc7-formal-canary-failure-lock.json"), 1<<20, &lock, true); err != nil {
		return Result{}, err
	}
	if lock.SchemaVersion != "modops.v450-rc7-formal-canary-failure-regression-lock.v1" || lock.FailedCandidate != "0.2.0-preview.4.5.0.rc.7" || lock.Classification != "RC7_WALKREGULARFILES_RELATIVE_PATH_CONTRACT_MISUSE" || !lock.RC7RerunProhibited {
		return Result{}, errors.New("v4.5.0 RC7 failure lock identity mismatch")
	}
	if !lock.CandidateRepositoryWriteAttempted || lock.FormalProfileWriteAttempted || lock.ModActivationAttempted || !lock.SourceArchiveIdentityStable || !lock.TargetPreflightLockMatched || !lock.ArchiveContentLockMatched || !lock.InstallPlanLockMatched || !lock.LootBridgeIdentityMatched {
		return Result{}, errors.New("v4.5.0 RC7 failure lock boundary mismatch")
	}
	if filepath.IsAbs(lock.Evidence.RelativePath) || filepath.Base(lock.Evidence.RelativePath) != lock.Evidence.Filename || strings.Contains(filepath.ToSlash(filepath.Clean(lock.Evidence.RelativePath)), "../") {
		return Result{}, errors.New("RC7 evidence path is not package-local")
	}
	ep := filepath.Join(root, filepath.FromSlash(lock.Evidence.RelativePath))
	info, err := os.Stat(ep)
	if err != nil {
		return Result{}, err
	}
	if !info.Mode().IsRegular() || info.Size() != lock.Evidence.SizeBytes {
		return Result{}, errors.New("RC7 evidence size/type mismatch")
	}
	h, err := hashx.FileStable(ep, 3)
	if err != nil {
		return Result{}, err
	}
	if !strings.EqualFold(h.SHA256, lock.Evidence.SHA256) {
		return Result{}, errors.New("RC7 evidence SHA mismatch")
	}
	zr, err := zip.OpenReader(ep)
	if err != nil {
		return Result{}, err
	}
	defer zr.Close()
	content := map[string][]byte{}
	seen := map[string]bool{}
	for _, f := range zr.File {
		if f.FileInfo().IsDir() {
			continue
		}
		key := strings.ToLower(f.Name)
		if seen[key] {
			return Result{}, fmt.Errorf("duplicate RC7 evidence member: %s", f.Name)
		}
		seen[key] = true
		if f.UncompressedSize64 > maxEvidenceMemberBytes {
			return Result{}, fmt.Errorf("oversized RC7 evidence member: %s", f.Name)
		}
		rc, e := f.Open()
		if e != nil {
			return Result{}, e
		}
		b, e := io.ReadAll(io.LimitReader(rc, maxEvidenceMemberBytes+1))
		_ = rc.Close()
		if e != nil {
			return Result{}, e
		}
		if len(b) > maxEvidenceMemberBytes {
			return Result{}, fmt.Errorf("oversized RC7 evidence member after read: %s", f.Name)
		}
		content[f.Name] = b
	}
	for _, req := range []string{"ARTIFACT-MANIFEST.json", "accepted-rc6-formal-activation-preflight.json", "accepted-rc6-windows-acceptance.json", "formal-profile-activation-canary.json", "formal-profile-activation-canary.md", "install-plan.json", "loot-bridge-lock.json"} {
		if _, ok := content[req]; !ok {
			return Result{}, fmt.Errorf("missing RC7 evidence member: %s", req)
		}
	}
	var mf artifactManifest
	if err := json.Unmarshal(content["ARTIFACT-MANIFEST.json"], &mf); err != nil {
		return Result{}, err
	}
	if len(mf.Files) != lock.ExpectedManifestPayloads {
		return Result{}, errors.New("RC7 manifest payload count mismatch")
	}
	for _, e := range mf.Files {
		b, ok := content[e.Path]
		if !ok {
			return Result{}, fmt.Errorf("manifest payload missing: %s", e.Path)
		}
		if int64(len(b)) != e.Size || !strings.EqualFold(hashx.Bytes(b), e.SHA256) {
			return Result{}, fmt.Errorf("manifest payload identity mismatch: %s", e.Path)
		}
	}
	rb, ok := content[lock.ExpectedReportMember]
	if !ok {
		return Result{}, errors.New("RC7 report missing")
	}
	reportSHA := hashx.Bytes(rb)
	if !strings.EqualFold(reportSHA, lock.ExpectedReportSHA256) {
		return Result{}, errors.New("RC7 report SHA mismatch")
	}
	var r report
	if err := json.Unmarshal(rb, &r); err != nil {
		return Result{}, err
	}
	if r.Version != lock.FailedCandidate || r.Passed || r.TransactionID != lock.ExpectedTransactionID || !r.RC6AcceptanceParentLocked || !r.TargetPreflightLockMatched || !r.ArchiveContentLockMatched || !r.InstallPlanLockMatched || !r.LootBridgeIdentityMatched || !r.SourceArchiveIdentityStable {
		return Result{}, errors.New("RC7 report failure identity mismatch")
	}
	failedAfterCandidate := r.RealMO2WriteAttempted && r.CandidateRepositoryWriteAttempted
	failedBeforeFormal := !r.FormalProfileWriteAttempted && !r.ModActivationAttempted && r.ActiveModlistSHA256 == "" && r.RestoredModlistSHA256 == "" && r.CandidateEntryCount == 0 && !r.ExactMO2WriteSetMatch && !r.CloudCallsMade
	if !failedAfterCandidate || !failedBeforeFormal {
		return Result{}, errors.New("RC7 evidence does not prove expected fail-closed boundary")
	}
	return Result{Passed: true, Classification: lock.Classification, EvidenceSHA256: strings.ToUpper(h.SHA256), EvidenceSizeBytes: info.Size(), ReportSHA256: strings.ToUpper(reportSHA), TransactionID: r.TransactionID, FailedAfterCandidateRepositoryWrite: true, FailedBeforeFormalProfileWrite: true, RC7RerunProhibited: true}, nil
}
