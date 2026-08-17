package v450rc111event62

import (
	"archive/zip"
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const (
	ContractRelativePath = "config/v450-rc11.1-event62-evidence-contract.json"
	maxBundleBytes       = int64(16 << 20)
	maxMemberBytes       = int64(2 << 20)
)

type Contract struct {
	SchemaVersion                          string   `json:"schema_version"`
	Candidate                              string   `json:"candidate"`
	Event                                  int      `json:"event"`
	Phase                                  string   `json:"phase"`
	ManifestMember                         string   `json:"manifest_member"`
	QualificationReportMember              string   `json:"qualification_report_member"`
	AcceptanceMember                       string   `json:"acceptance_member"`
	ExpectedMembers                        []string `json:"expected_members"`
	ParentEvent                            int      `json:"parent_event"`
	ParentCandidate                        string   `json:"parent_candidate"`
	ParentEvidenceSHA256                   string   `json:"parent_evidence_sha256"`
	QualificationMode                      string   `json:"qualification_mode"`
	ExpectedExecutorState                  string   `json:"expected_executor_state"`
	RC10RerunAuthorized                    bool     `json:"rc10_rerun_authorized"`
	RecoveryRerunAuthorized                bool     `json:"recovery_rerun_authorized"`
	SyntheticCandidateRerunAuthorized      bool     `json:"synthetic_candidate_rerun_authorized"`
	ModlistRerunAuthorized                 bool     `json:"modlist_rerun_authorized"`
	ProductionFormalProfileWriteAuthorized bool     `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool     `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool     `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool     `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                   bool     `json:"cloud_calls_authorized"`
}

type ManifestEntry struct {
	Path   string `json:"path"`
	Size   int64  `json:"size_bytes"`
	SHA256 string `json:"sha256"`
}

type Manifest struct {
	SchemaVersion string          `json:"schema_version"`
	Files         []ManifestEntry `json:"files"`
}

type QualificationReport struct {
	SchemaVersion                          string `json:"schema_version"`
	Version                                string `json:"version"`
	GeneratedAt                            string `json:"generated_at"`
	Passed                                 bool   `json:"passed"`
	Phase                                  string `json:"phase"`
	ParentEvent                            int    `json:"parent_event"`
	ParentCandidate                        string `json:"parent_candidate"`
	ParentEvidenceSHA256                   string `json:"parent_evidence_sha256"`
	ParentAcceptanceLocked                 bool   `json:"parent_acceptance_locked"`
	ParentScenarioCount                    int    `json:"parent_scenario_count"`
	ParentScenariosPassed                  int    `json:"parent_scenarios_passed"`
	ParentRecoveryUsedScenarios            int    `json:"parent_recovery_used_scenarios"`
	CommitPathModel                        string `json:"commit_path_model"`
	CommitPathQualificationMode            string `json:"commit_path_qualification_mode"`
	CommitExecutionAttempted               bool   `json:"commit_execution_attempted"`
	CommitExecutionAuthorized              bool   `json:"commit_execution_authorized"`
	FormalProfileWriteAttempted            bool   `json:"formal_profile_write_attempted"`
	ModActivationAttempted                 bool   `json:"mod_activation_attempted"`
	RC10RerunAttempted                     bool   `json:"rc10_rerun_attempted"`
	RecoveryRerunAttempted                 bool   `json:"recovery_rerun_attempted"`
	SyntheticCandidateRerunAttempted       bool   `json:"synthetic_candidate_rerun_attempted"`
	ModlistRerunAttempted                  bool   `json:"modlist_rerun_attempted"`
	ProtectedTargetsUnchanged              bool   `json:"protected_targets_unchanged"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool   `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                   bool   `json:"cloud_calls_authorized"`
	NextGate                               string `json:"next_gate"`
}

type Acceptance struct {
	SchemaVersion                          string `json:"schema_version"`
	Candidate                              string `json:"candidate"`
	Event                                  int    `json:"event"`
	Acceptance                             string `json:"acceptance"`
	Phase                                  string `json:"phase"`
	QualificationReportMember              string `json:"qualification_report_member"`
	QualificationReportSHA256              string `json:"qualification_report_sha256"`
	PackageVerificationPassed              bool   `json:"package_verification_passed"`
	PowerShellCompatibilityPassed          bool   `json:"powershell_compatibility_passed"`
	RC11StaticFailureRegressionPassed      bool   `json:"rc11_static_failure_regression_passed"`
	RC10WindowsParentVerifyPassed          bool   `json:"rc10_windows_parent_verify_passed"`
	CommitPathQualificationPassed          bool   `json:"commit_path_qualification_passed"`
	CommitPathQualificationMode            string `json:"commit_path_qualification_mode"`
	ParentEvent                            int    `json:"parent_event"`
	ParentCandidate                        string `json:"parent_candidate"`
	ParentEvidenceSHA256                   string `json:"parent_evidence_sha256"`
	ProtectedTargetsUnchanged              bool   `json:"protected_targets_unchanged"`
	RC10RerunAttempted                     bool   `json:"rc10_rerun_attempted"`
	RecoveryRerunAttempted                 bool   `json:"recovery_rerun_attempted"`
	SyntheticCandidateRerunAttempted       bool   `json:"synthetic_candidate_rerun_attempted"`
	ModlistRerunAttempted                  bool   `json:"modlist_rerun_attempted"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool   `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                   bool   `json:"cloud_calls_authorized"`
	GeneratedAt                            string `json:"generated_at"`
	TestExecutorState                      string `json:"test_executor_state"`
}

type Result struct {
	Passed                                 bool   `json:"passed"`
	Classification                         string `json:"classification"`
	Candidate                              string `json:"candidate"`
	Event                                  int    `json:"event"`
	EvidenceSHA256                         string `json:"evidence_sha256"`
	EvidenceSizeBytes                      int64  `json:"evidence_size_bytes"`
	QualificationReportSHA256              string `json:"qualification_report_sha256"`
	QualificationMode                      string `json:"qualification_mode"`
	ProtectedTargetsUnchanged              bool   `json:"protected_targets_unchanged"`
	AcceptanceSealed                       bool   `json:"acceptance_sealed"`
	HumanAuthorizationArtifactAccepted     bool   `json:"human_authorization_artifact_accepted"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
}

func LoadContract(root string) (Contract, error) {
	var c Contract
	data, err := jsonx.ReadFileBytes(filepath.Join(root, filepath.FromSlash(ContractRelativePath)), 64<<10)
	if err != nil {
		return Contract{}, err
	}
	if err := jsonx.DecodeOneUnique(data, &c, true, true); err != nil {
		return Contract{}, fmt.Errorf("decode Event 62 evidence contract: %w", err)
	}
	if c.SchemaVersion != "modops.v450-rc11.1-event62-evidence-contract.v1" || c.Candidate != "0.2.0-preview.4.5.0.rc.11.1" || c.Event != 62 || c.Phase != "FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION" {
		return Contract{}, errors.New("Event 62 evidence contract identity mismatch")
	}
	if c.ManifestMember != "ARTIFACT-MANIFEST.json" || c.QualificationReportMember != "formal-profile-activation-commit-path-qualification.json" || c.AcceptanceMember != "event62-windows-acceptance.json" {
		return Contract{}, errors.New("Event 62 evidence contract member identity mismatch")
	}
	expected := []string{c.ManifestMember, c.QualificationReportMember, c.AcceptanceMember}
	if !sameStringSet(c.ExpectedMembers, expected) {
		return Contract{}, errors.New("Event 62 evidence contract member set mismatch")
	}
	if c.ParentEvent != 61 || c.ParentCandidate != "0.2.0-preview.4.5.0.rc.10" || !strings.EqualFold(c.ParentEvidenceSHA256, "568C1F8469D4339C2C65E4B4B6598A5D31395643AC312BA11022CCE17950DBF1") || c.QualificationMode != "EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION" || c.ExpectedExecutorState != "WAITING_FOR_V450_POST_RC11_HUMAN_AUTHORIZATION_DECISION" {
		return Contract{}, errors.New("Event 62 evidence contract lineage mismatch")
	}
	if c.RC10RerunAuthorized || c.RecoveryRerunAuthorized || c.SyntheticCandidateRerunAuthorized || c.ModlistRerunAuthorized || c.ProductionFormalProfileWriteAuthorized || c.ProductionModActivationAuthorized || c.LootCandidateSortAuthorized || c.LoadOrderApplyAuthorized || c.CloudCallsAuthorized {
		return Contract{}, errors.New("Event 62 evidence contract grants prohibited capability")
	}
	return c, nil
}

func Verify(root, evidencePath string) (Result, error) {
	c, err := LoadContract(root)
	if err != nil {
		return Result{}, err
	}
	if strings.TrimSpace(evidencePath) == "" {
		return Result{}, errors.New("Event 62 evidence path is required")
	}
	bundle, evidenceSHA, err := readStableEvidence(evidencePath)
	if err != nil {
		return Result{}, err
	}
	zr, err := zip.NewReader(bytes.NewReader(bundle), int64(len(bundle)))
	if err != nil {
		return Result{}, fmt.Errorf("open Event 62 evidence ZIP: %w", err)
	}
	content := map[string][]byte{}
	seenFold := map[string]string{}
	for _, f := range zr.File {
		n := filepath.ToSlash(f.Name)
		if f.FileInfo().IsDir() {
			return Result{}, fmt.Errorf("directory member prohibited in Event 62 evidence: %s", n)
		}
		if !f.FileInfo().Mode().IsRegular() {
			return Result{}, fmt.Errorf("special entry prohibited in Event 62 evidence: %s", n)
		}
		windowsDrive := len(n) >= 2 && n[1] == ':'
		if n == "" || filepath.IsAbs(n) || windowsDrive || strings.HasPrefix(n, "/") || strings.Contains(n, "\\") || filepath.Clean(n) != n || n == "." || strings.HasPrefix(n, "../") || strings.Contains(n, "/../") {
			return Result{}, fmt.Errorf("unsafe Event 62 evidence member: %s", n)
		}
		fold := strings.ToLower(n)
		if prior, ok := seenFold[fold]; ok {
			return Result{}, fmt.Errorf("duplicate/case-colliding Event 62 evidence member: %s and %s", prior, n)
		}
		seenFold[fold] = n
		if f.UncompressedSize64 > uint64(maxMemberBytes) {
			return Result{}, fmt.Errorf("oversized Event 62 evidence member: %s", n)
		}
		rc, err := f.Open()
		if err != nil {
			return Result{}, err
		}
		b, readErr := io.ReadAll(io.LimitReader(rc, maxMemberBytes+1))
		closeErr := rc.Close()
		if readErr != nil {
			return Result{}, readErr
		}
		if closeErr != nil {
			return Result{}, closeErr
		}
		if int64(len(b)) > maxMemberBytes {
			return Result{}, fmt.Errorf("oversized Event 62 evidence member after read: %s", n)
		}
		content[n] = b
	}
	if !sameStringSet(mapKeys(content), c.ExpectedMembers) {
		return Result{}, errors.New("Event 62 evidence ZIP exact member set mismatch")
	}

	var manifest Manifest
	if err := jsonx.DecodeOneUnique(content[c.ManifestMember], &manifest, true, true); err != nil {
		return Result{}, fmt.Errorf("decode Event 62 manifest: %w", err)
	}
	if manifest.SchemaVersion != "modops.event62-artifact-manifest.v1" || len(manifest.Files) != 2 {
		return Result{}, errors.New("Event 62 manifest identity/payload count mismatch")
	}
	manifestSeen := map[string]bool{}
	for _, e := range manifest.Files {
		if e.Path != c.QualificationReportMember && e.Path != c.AcceptanceMember {
			return Result{}, fmt.Errorf("unexpected Event 62 manifest payload: %s", e.Path)
		}
		if manifestSeen[e.Path] {
			return Result{}, fmt.Errorf("duplicate Event 62 manifest payload: %s", e.Path)
		}
		manifestSeen[e.Path] = true
		b := content[e.Path]
		if e.Size != int64(len(b)) || !strings.EqualFold(e.SHA256, hashx.Bytes(b)) {
			return Result{}, fmt.Errorf("Event 62 manifest payload identity mismatch: %s", e.Path)
		}
	}
	if !manifestSeen[c.QualificationReportMember] || !manifestSeen[c.AcceptanceMember] {
		return Result{}, errors.New("Event 62 manifest missing required payload")
	}

	var q QualificationReport
	if err := jsonx.DecodeOneUnique(content[c.QualificationReportMember], &q, true, true); err != nil {
		return Result{}, fmt.Errorf("decode Event 62 qualification report: %w", err)
	}
	qTime, err := validateQualification(c, q)
	if err != nil {
		return Result{}, err
	}
	qSHA := strings.ToUpper(hashx.Bytes(content[c.QualificationReportMember]))

	var a Acceptance
	if err := jsonx.DecodeOneUnique(content[c.AcceptanceMember], &a, true, true); err != nil {
		return Result{}, fmt.Errorf("decode Event 62 acceptance: %w", err)
	}
	aTime, err := validateAcceptance(c, a, qSHA)
	if err != nil {
		return Result{}, err
	}
	if aTime.Before(qTime) {
		return Result{}, errors.New("Event 62 acceptance timestamp precedes qualification timestamp")
	}

	return Result{
		Passed:                                 true,
		Classification:                         "EVENT62_RC11_1_WINDOWS_COMMIT_PATH_QUALIFICATION_PASS_VERIFIED_NOT_SEALED",
		Candidate:                              c.Candidate,
		Event:                                  c.Event,
		EvidenceSHA256:                         strings.ToUpper(evidenceSHA),
		EvidenceSizeBytes:                      int64(len(bundle)),
		QualificationReportSHA256:              qSHA,
		QualificationMode:                      c.QualificationMode,
		ProtectedTargetsUnchanged:              true,
		AcceptanceSealed:                       false,
		HumanAuthorizationArtifactAccepted:     false,
		ProductionFormalProfileWriteAuthorized: false,
		ProductionModActivationAuthorized:      false,
	}, nil
}

func validateQualification(c Contract, q QualificationReport) (time.Time, error) {
	generatedAt, err := parseEvidenceTime(q.GeneratedAt)
	if err != nil {
		return time.Time{}, fmt.Errorf("Event 62 qualification generated_at: %w", err)
	}
	if q.SchemaVersion != "modops.v450-formal-activation-commit-path-qualification.v1" || q.Version != c.Candidate || !q.Passed || q.Phase != c.Phase || q.ParentEvent != c.ParentEvent || q.ParentCandidate != c.ParentCandidate || !strings.EqualFold(q.ParentEvidenceSHA256, c.ParentEvidenceSHA256) || !q.ParentAcceptanceLocked || q.ParentScenarioCount != 8 || q.ParentScenariosPassed != 8 || q.ParentRecoveryUsedScenarios != 2 {
		return time.Time{}, errors.New("Event 62 qualification identity/parent mismatch")
	}
	if q.CommitPathModel != "ACCEPTED_RC8_ATOMIC_MODLIST_REPLACE_PLUS_RC10_FAILURE_RECOVERY_PROOF" || q.CommitPathQualificationMode != c.QualificationMode || !q.ProtectedTargetsUnchanged || q.NextGate != "HUMAN_REVIEW_BEFORE_ANY_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION" {
		return time.Time{}, errors.New("Event 62 qualification model/gate mismatch")
	}
	if q.CommitExecutionAttempted || q.CommitExecutionAuthorized || q.FormalProfileWriteAttempted || q.ModActivationAttempted || q.RC10RerunAttempted || q.RecoveryRerunAttempted || q.SyntheticCandidateRerunAttempted || q.ModlistRerunAttempted || q.ProductionFormalProfileWriteAuthorized || q.ProductionModActivationAuthorized || q.LootCandidateSortAuthorized || q.LoadOrderApplyAuthorized || q.CloudCallsAuthorized {
		return time.Time{}, errors.New("Event 62 qualification write/rerun boundary violated")
	}
	return generatedAt, nil
}

func validateAcceptance(c Contract, a Acceptance, qSHA string) (time.Time, error) {
	generatedAt, err := parseEvidenceTime(a.GeneratedAt)
	if err != nil {
		return time.Time{}, fmt.Errorf("Event 62 acceptance generated_at: %w", err)
	}
	if a.SchemaVersion != "modops.v450-rc11.1-event62-windows-acceptance.v1" || a.Candidate != c.Candidate || a.Event != c.Event || a.Acceptance != "PASS" || a.Phase != c.Phase || a.QualificationReportMember != c.QualificationReportMember || !strings.EqualFold(a.QualificationReportSHA256, qSHA) {
		return time.Time{}, errors.New("Event 62 acceptance identity/report mismatch")
	}
	if !a.PackageVerificationPassed || !a.PowerShellCompatibilityPassed || !a.RC11StaticFailureRegressionPassed || !a.RC10WindowsParentVerifyPassed || !a.CommitPathQualificationPassed || a.CommitPathQualificationMode != c.QualificationMode || a.ParentEvent != c.ParentEvent || a.ParentCandidate != c.ParentCandidate || !strings.EqualFold(a.ParentEvidenceSHA256, c.ParentEvidenceSHA256) || !a.ProtectedTargetsUnchanged || a.TestExecutorState != c.ExpectedExecutorState {
		return time.Time{}, errors.New("Event 62 acceptance proof matrix mismatch")
	}
	if a.RC10RerunAttempted || a.RecoveryRerunAttempted || a.SyntheticCandidateRerunAttempted || a.ModlistRerunAttempted || a.ProductionFormalProfileWriteAuthorized || a.ProductionModActivationAuthorized || a.LootCandidateSortAuthorized || a.LoadOrderApplyAuthorized || a.CloudCallsAuthorized {
		return time.Time{}, errors.New("Event 62 acceptance capability boundary violated")
	}
	return generatedAt, nil
}

func readStableEvidence(path string) ([]byte, string, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, "", fmt.Errorf("open Event 62 evidence: %w", err)
	}
	defer f.Close()
	before, err := f.Stat()
	if err != nil {
		return nil, "", err
	}
	if !before.Mode().IsRegular() || before.Size() <= 0 || before.Size() > maxBundleBytes {
		return nil, "", errors.New("Event 62 evidence bundle size/type out of bounds")
	}
	b, err := io.ReadAll(io.LimitReader(f, maxBundleBytes+1))
	if err != nil {
		return nil, "", err
	}
	if int64(len(b)) != before.Size() || int64(len(b)) > maxBundleBytes {
		return nil, "", errors.New("Event 62 evidence bundle changed or exceeded size while reading")
	}
	after, err := f.Stat()
	if err != nil {
		return nil, "", err
	}
	pathAfter, err := os.Lstat(path)
	if err != nil {
		return nil, "", err
	}
	if !os.SameFile(before, after) || !os.SameFile(after, pathAfter) || before.Size() != after.Size() || before.ModTime().UnixNano() != after.ModTime().UnixNano() || before.Mode() != after.Mode() {
		return nil, "", errors.New("Event 62 evidence path/file identity changed while reading")
	}
	return b, hashx.Bytes(b), nil
}

func parseEvidenceTime(value string) (time.Time, error) {
	if strings.TrimSpace(value) == "" {
		return time.Time{}, errors.New("timestamp is empty")
	}
	t, err := time.Parse(time.RFC3339Nano, value)
	if err != nil {
		return time.Time{}, err
	}
	_, offset := t.Zone()
	if offset != 0 {
		return time.Time{}, errors.New("timestamp must use UTC offset")
	}
	return t, nil
}

func mapKeys(m map[string][]byte) []string {
	out := make([]string, 0, len(m))
	for k := range m {
		out = append(out, k)
	}
	return out
}

func sameStringSet(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	aa := append([]string(nil), a...)
	bb := append([]string(nil), b...)
	sort.Strings(aa)
	sort.Strings(bb)
	for i := range aa {
		if aa[i] != bb[i] {
			return false
		}
	}
	return true
}
