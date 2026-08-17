package v450rc9failure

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

const maxEvidenceMemberBytes = 4 * 1024 * 1024

type ArtifactLock struct {
	Filename     string `json:"filename"`
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
}

type Lock struct {
	SchemaVersion                 string       `json:"schema_version"`
	FailedCandidate               string       `json:"failed_candidate"`
	Classification                string       `json:"classification"`
	Evidence                      ArtifactLock `json:"evidence"`
	ExpectedReportMember          string       `json:"expected_report_member"`
	ExpectedReportSHA256          string       `json:"expected_report_sha256"`
	ExpectedManifestPayloads      int          `json:"expected_manifest_payloads"`
	ExpectedScenario              string       `json:"expected_scenario"`
	ExpectedTransactionID         string       `json:"expected_transaction_id"`
	ExpectedScenarioCount         int          `json:"expected_scenario_count"`
	ExpectedScenariosPassed       int          `json:"expected_scenarios_passed"`
	ExpectedRecoveryUsedScenarios int          `json:"expected_recovery_used_scenarios"`
	ExpectedProblemPathSuffix     string       `json:"expected_problem_path_suffix"`
	ExpectedProblemText           string       `json:"expected_problem_text"`
	FormalProfileUnchanged        bool         `json:"formal_profile_unchanged"`
	CandidateModRemoved           bool         `json:"candidate_mod_removed"`
	FormalTempRemoved             bool         `json:"formal_temp_removed"`
	RecoveryJournalRemoved        bool         `json:"recovery_journal_removed"`
	BackupRemoved                 bool         `json:"backup_removed"`
	FormalProfileWriteAttempted   bool         `json:"formal_profile_write_attempted"`
	ModActivationAttempted        bool         `json:"mod_activation_attempted"`
	RecoveryMatrixRootRemoved     bool         `json:"recovery_matrix_root_removed"`
	RC9RerunProhibited            bool         `json:"rc9_rerun_prohibited"`
}

type manifestEntry struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
	Size   int64  `json:"size"`
}
type artifactManifest struct {
	Files []manifestEntry `json:"files"`
}

type scenario struct {
	Scenario                    string `json:"scenario"`
	TransactionID               string `json:"transaction_id"`
	ExpectedFailure             bool   `json:"expected_failure"`
	InjectedFailure             bool   `json:"injected_failure"`
	RecoveryUsed                bool   `json:"recovery_used"`
	RollbackSucceeded           bool   `json:"rollback_succeeded"`
	TransactionResult           string `json:"transaction_result"`
	FormalProfileUnchanged      bool   `json:"formal_profile_unchanged"`
	CandidateModRemoved         bool   `json:"candidate_mod_removed"`
	FormalTempRemoved           bool   `json:"formal_temp_removed"`
	RecoveryJournalRemoved      bool   `json:"recovery_journal_removed"`
	BackupRemoved               bool   `json:"backup_removed"`
	FormalProfileWriteAttempted bool   `json:"formal_profile_write_attempted"`
	ModActivationAttempted      bool   `json:"mod_activation_attempted"`
}

type report struct {
	Version                      string     `json:"version"`
	Passed                       bool       `json:"passed"`
	ScenarioCount                int        `json:"scenario_count"`
	ScenariosPassed              int        `json:"scenarios_passed"`
	RecoveryUsedScenarios        int        `json:"recovery_used_scenarios"`
	Scenarios                    []scenario `json:"scenarios"`
	RecoveryMatrixRootRemoved    bool       `json:"recovery_matrix_root_removed"`
	FormalProfileWriteAttempted  bool       `json:"formal_profile_write_attempted"`
	ModActivationAttempted       bool       `json:"mod_activation_attempted"`
	ProductionFormalWriteAllowed bool       `json:"production_formal_profile_write_authorized"`
	ProductionActivationAllowed  bool       `json:"production_mod_activation_authorized"`
	LootCandidateSortExecuted    bool       `json:"loot_candidate_sort_executed"`
	LoadOrderApplied             bool       `json:"load_order_applied"`
	CloudCallsMade               bool       `json:"cloud_calls_made"`
	Problems                     []string   `json:"problems"`
}

type Result struct {
	Passed                 bool   `json:"passed"`
	Classification         string `json:"classification"`
	EvidenceSHA256         string `json:"evidence_sha256"`
	EvidenceSizeBytes      int64  `json:"evidence_size_bytes"`
	ReportSHA256           string `json:"report_sha256"`
	Scenario               string `json:"scenario"`
	TransactionID          string `json:"transaction_id"`
	RollbackHadSucceeded   bool   `json:"rollback_had_succeeded"`
	FailureWasPostRollback bool   `json:"failure_was_post_rollback"`
	RC9RerunProhibited     bool   `json:"rc9_rerun_prohibited"`
}

func Verify(root string) (Result, error) {
	var lock Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc9-formal-failure-regression-lock.json"), 1<<20, &lock, true); err != nil {
		return Result{}, err
	}
	if lock.SchemaVersion != "modops.v450-rc9-formal-failure-regression-lock.v1" || lock.FailedCandidate != "0.2.0-preview.4.5.0.rc.9" || lock.Classification != "RC9_DUPLICATE_POST_ROLLBACK_EMERGENCY_CLEANUP" || !lock.RC9RerunProhibited {
		return Result{}, errors.New("v4.5.0 RC9 failure lock identity mismatch")
	}
	if filepath.IsAbs(lock.Evidence.RelativePath) || filepath.Base(lock.Evidence.RelativePath) != lock.Evidence.Filename || strings.Contains(filepath.ToSlash(filepath.Clean(lock.Evidence.RelativePath)), "../") {
		return Result{}, errors.New("RC9 evidence path is not package-local")
	}
	ep := filepath.Join(root, filepath.FromSlash(lock.Evidence.RelativePath))
	info, err := os.Stat(ep)
	if err != nil {
		return Result{}, err
	}
	if !info.Mode().IsRegular() || info.Size() != lock.Evidence.SizeBytes {
		return Result{}, errors.New("RC9 evidence size/type mismatch")
	}
	h, err := hashx.FileStable(ep, 3)
	if err != nil {
		return Result{}, err
	}
	if !strings.EqualFold(h.SHA256, lock.Evidence.SHA256) {
		return Result{}, errors.New("RC9 evidence SHA mismatch")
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
		k := strings.ToLower(f.Name)
		if seen[k] {
			return Result{}, fmt.Errorf("duplicate RC9 evidence member: %s", f.Name)
		}
		seen[k] = true
		if f.UncompressedSize64 > maxEvidenceMemberBytes {
			return Result{}, fmt.Errorf("oversized RC9 evidence member: %s", f.Name)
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
			return Result{}, fmt.Errorf("oversized RC9 evidence member after read: %s", f.Name)
		}
		content[f.Name] = b
	}
	for _, req := range []string{"ARTIFACT-MANIFEST.json", "accepted-rc6-formal-activation-preflight.json", "accepted-rc8-formal-activation-canary.json", "accepted-rc8-windows-acceptance.json", "formal-profile-activation-failure-matrix.json", "formal-profile-activation-failure-matrix.md", "install-plan.json", "loot-bridge-lock.json"} {
		if _, ok := content[req]; !ok {
			return Result{}, fmt.Errorf("missing RC9 evidence member: %s", req)
		}
	}
	var mf artifactManifest
	if err := json.Unmarshal(content["ARTIFACT-MANIFEST.json"], &mf); err != nil {
		return Result{}, err
	}
	if len(mf.Files) != lock.ExpectedManifestPayloads {
		return Result{}, errors.New("RC9 manifest payload count mismatch")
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
		return Result{}, errors.New("RC9 report missing")
	}
	reportSHA := hashx.Bytes(rb)
	if !strings.EqualFold(reportSHA, lock.ExpectedReportSHA256) {
		return Result{}, errors.New("RC9 report SHA mismatch")
	}
	var r report
	if err := json.Unmarshal(rb, &r); err != nil {
		return Result{}, err
	}
	if r.Version != lock.FailedCandidate || r.Passed || r.ScenarioCount != lock.ExpectedScenarioCount || r.ScenariosPassed != lock.ExpectedScenariosPassed || r.RecoveryUsedScenarios != lock.ExpectedRecoveryUsedScenarios || len(r.Scenarios) != 1 || len(r.Problems) != 1 {
		return Result{}, errors.New("RC9 failure matrix identity mismatch")
	}
	s := r.Scenarios[0]
	if s.Scenario != lock.ExpectedScenario || s.TransactionID != lock.ExpectedTransactionID || !s.ExpectedFailure || !s.InjectedFailure || s.RecoveryUsed || !s.RollbackSucceeded || s.TransactionResult != "EXPECTED_FAILURE_ROLLED_BACK" {
		return Result{}, errors.New("RC9 scenario failure identity mismatch")
	}
	if s.FormalProfileUnchanged != lock.FormalProfileUnchanged || s.CandidateModRemoved != lock.CandidateModRemoved || s.FormalTempRemoved != lock.FormalTempRemoved || s.RecoveryJournalRemoved != lock.RecoveryJournalRemoved || s.BackupRemoved != lock.BackupRemoved || s.FormalProfileWriteAttempted != lock.FormalProfileWriteAttempted || s.ModActivationAttempted != lock.ModActivationAttempted {
		return Result{}, errors.New("RC9 rollback boundary mismatch")
	}
	if r.RecoveryMatrixRootRemoved != lock.RecoveryMatrixRootRemoved || r.FormalProfileWriteAttempted || r.ModActivationAttempted || r.ProductionFormalWriteAllowed || r.ProductionActivationAllowed || r.LootCandidateSortExecuted || r.LoadOrderApplied || r.CloudCallsMade {
		return Result{}, errors.New("RC9 aggregate boundary mismatch")
	}
	problem := strings.ReplaceAll(r.Problems[0], "/", "\\")
	if !strings.Contains(strings.ToLower(problem), strings.ToLower(lock.ExpectedProblemPathSuffix)) || !strings.Contains(problem, lock.ExpectedProblemText) {
		return Result{}, errors.New("RC9 problem does not prove missing post-rollback backup path")
	}
	return Result{Passed: true, Classification: lock.Classification, EvidenceSHA256: strings.ToUpper(h.SHA256), EvidenceSizeBytes: info.Size(), ReportSHA256: strings.ToUpper(reportSHA), Scenario: s.Scenario, TransactionID: s.TransactionID, RollbackHadSucceeded: true, FailureWasPostRollback: true, RC9RerunProhibited: true}, nil
}
