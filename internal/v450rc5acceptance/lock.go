package v450rc5acceptance

import (
	"archive/zip"
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/activation"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const maxEvidenceMemberBytes = 16 * 1024 * 1024

type ArtifactLock struct {
	Filename     string `json:"filename"`
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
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
	ReportMember          string   `json:"report_member"`
	ReportSHA256          string   `json:"report_sha256"`
	Passed                bool     `json:"passed"`
	ScenarioCount         int      `json:"scenario_count"`
	ScenariosPassed       int      `json:"scenarios_passed"`
	RecoveryUsedScenarios int      `json:"recovery_used_scenarios"`
	RecoveryScenarios     []string `json:"recovery_scenarios"`
	FormalProfileSHA256   string   `json:"formal_profile_sha256"`
	OverwriteSHA256       string   `json:"overwrite_sha256"`
	ModsInventorySHA256   string   `json:"mods_inventory_sha256"`
}

type Lock struct {
	SchemaVersion                     string            `json:"schema_version"`
	AcceptedCandidate                 string            `json:"accepted_candidate"`
	Classification                    string            `json:"classification"`
	Evidence                          ArtifactLock      `json:"evidence"`
	ReleaseCheckpoint                 ReleaseCheckpoint `json:"release_checkpoint"`
	Expected                          Expected          `json:"expected"`
	FormalProfileWriteAuthorized      bool              `json:"formal_profile_write_authorized"`
	ProductionModActivationAuthorized bool              `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized       bool              `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized          bool              `json:"load_order_apply_authorized"`
	CloudCallsAuthorized              bool              `json:"cloud_calls_authorized"`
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
	Product       string `json:"product"`
	Phase         string `json:"phase"`
	Passed        bool   `json:"passed"`
	ChecksTotal   int    `json:"checks_total"`
	ChecksPassed  int    `json:"checks_passed"`
	ChecksFailed  int    `json:"checks_failed"`
	Artifacts     struct {
		Delivery struct {
			SizeBytes int64  `json:"size_bytes"`
			SHA256    string `json:"sha256"`
		} `json:"delivery"`
		Win64 struct {
			SizeBytes int64  `json:"size_bytes"`
			SHA256    string `json:"sha256"`
		} `json:"win64"`
		Source struct {
			SizeBytes int64  `json:"size_bytes"`
			SHA256    string `json:"sha256"`
		} `json:"source"`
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
	ScenarioCount                  int    `json:"scenario_count"`
	ScenariosPassed                int    `json:"scenarios_passed"`
	RecoveryUsedScenarios          int    `json:"recovery_used_scenarios"`
	ProtectedTargetsUnchanged      bool   `json:"protected_targets_unchanged"`
	ProductionActivationAuthorized bool   `json:"production_activation_authorized"`
}

func Verify(root string) (Result, activation.ActivationFailureMatrixReport, error) {
	var lock Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc5-windows-acceptance-lock.json"), 1024*1024, &lock, true); err != nil {
		return Result{}, activation.ActivationFailureMatrixReport{}, err
	}
	if lock.SchemaVersion != "modops.v450-rc5-windows-acceptance-lock.v1" || lock.AcceptedCandidate != "0.2.0-preview.4.5.0.rc.5" || lock.Classification != "WINDOWS_ACTIVATION_FAILURE_INJECTION_RECOVERY_QUALIFICATION_PASS" {
		return Result{}, activation.ActivationFailureMatrixReport{}, errors.New("v4.5.0 RC5 acceptance lock identity mismatch")
	}
	if lock.FormalProfileWriteAuthorized || lock.ProductionModActivationAuthorized || lock.LootCandidateSortAuthorized || lock.LoadOrderApplyAuthorized || lock.CloudCallsAuthorized {
		return Result{}, activation.ActivationFailureMatrixReport{}, errors.New("v4.5.0 RC5 acceptance capability boundary mismatch")
	}

	evidencePath, info, h, err := verifyPackageLocalFile(root, lock.Evidence.RelativePath, lock.Evidence.Filename, lock.Evidence.SizeBytes, lock.Evidence.SHA256)
	if err != nil {
		return Result{}, activation.ActivationFailureMatrixReport{}, fmt.Errorf("RC5 evidence: %w", err)
	}
	content, err := readEvidence(evidencePath)
	if err != nil {
		return Result{}, activation.ActivationFailureMatrixReport{}, err
	}
	required := []string{
		"ARTIFACT-MANIFEST.json",
		"accepted-rc3-target-preflight.json",
		"accepted-rc4-isolated-activation-qualification.json",
		"accepted-rc4-windows-acceptance.json",
		"activation-failure-matrix.json",
		"activation-failure-matrix.md",
		"install-plan.json",
		"loot-bridge-lock.json",
	}
	for _, req := range required {
		if _, ok := content[req]; !ok {
			return Result{}, activation.ActivationFailureMatrixReport{}, fmt.Errorf("missing RC5 evidence member: %s", req)
		}
	}
	var mf artifactManifest
	if err := json.Unmarshal(content["ARTIFACT-MANIFEST.json"], &mf); err != nil {
		return Result{}, activation.ActivationFailureMatrixReport{}, err
	}
	if mf.SchemaVersion != "modops.artifact-manifest.v4.2.0" || mf.Product != "Skyrim ModOps TW v4.5.0 RC5 Activation Failure-Injection + Recovery Qualification" || mf.Version != lock.AcceptedCandidate || mf.Kind != "V450_RC5_ACTIVATION_FAILURE_INJECTION" {
		return Result{}, activation.ActivationFailureMatrixReport{}, errors.New("RC5 artifact manifest identity mismatch")
	}
	if len(content) != 8 || len(mf.Files) != 7 {
		return Result{}, activation.ActivationFailureMatrixReport{}, errors.New("RC5 artifact physical/manifest entry count mismatch")
	}
	seenManifest := map[string]bool{}
	for _, e := range mf.Files {
		if seenManifest[strings.ToLower(e.Path)] {
			return Result{}, activation.ActivationFailureMatrixReport{}, errors.New("duplicate RC5 manifest path")
		}
		seenManifest[strings.ToLower(e.Path)] = true
		b, ok := content[e.Path]
		if !ok || int64(len(b)) != e.Size || !strings.EqualFold(hashx.Bytes(b), e.SHA256) {
			return Result{}, activation.ActivationFailureMatrixReport{}, fmt.Errorf("RC5 manifest payload identity mismatch: %s", e.Path)
		}
	}
	rb, ok := content[lock.Expected.ReportMember]
	if !ok || !strings.EqualFold(hashx.Bytes(rb), lock.Expected.ReportSHA256) {
		return Result{}, activation.ActivationFailureMatrixReport{}, errors.New("RC5 accepted report SHA-256 mismatch")
	}
	var report activation.ActivationFailureMatrixReport
	if err := json.Unmarshal(rb, &report); err != nil {
		return Result{}, activation.ActivationFailureMatrixReport{}, err
	}
	if report.SchemaVersion != "modops.v450-activation-failure-matrix.v1" || report.Version != lock.AcceptedCandidate || report.Phase != "ACTIVATION_FAILURE_INJECTION_RECOVERY_QUALIFICATION" || report.Passed != lock.Expected.Passed || !report.Passed || report.ScenarioCount != lock.Expected.ScenarioCount || report.ScenariosPassed != lock.Expected.ScenariosPassed || report.RecoveryUsedScenarios != lock.Expected.RecoveryUsedScenarios {
		return Result{}, activation.ActivationFailureMatrixReport{}, errors.New("RC5 accepted matrix identity/result mismatch")
	}
	if !report.AllExpectedFailuresRolledBack || !report.AllTargetPreflightLocksMatched || !report.AllRC4AcceptanceParentLocksMatched || !report.AllArchiveLocksMatched || !report.AllInstallPlanLocksMatched || !report.AllLootBridgeLocksMatched || !report.AllMO2WriteSetsWithinAllowed || !report.AllSourceIdentitiesStable || !report.AllDisposableArtifactsRemoved || !report.AllRecoveryJournalsRemoved || !report.AllProtectedTargetsUnchanged || !report.AllBlockedProcessInventoriesZero {
		return Result{}, activation.ActivationFailureMatrixReport{}, errors.New("RC5 accepted aggregate safety contract mismatch")
	}
	if !report.RealMO2WriteAttempted || report.RealMO2WriteScope != "DISPOSABLE_QUALIFICATION_MOD_AND_PROFILE_ONLY" || !report.ModActivationAttempted || report.ModActivationScope != "DISPOSABLE_PROFILE_ONLY" || report.FormalProfileWriteAttempted || report.ProductionModActivationAuthorized || report.LootCandidateSortExecuted || report.LoadOrderApplied || report.CloudCallsMade {
		return Result{}, activation.ActivationFailureMatrixReport{}, errors.New("RC5 accepted capability/write boundary mismatch")
	}
	expectedScenarios := []string{
		"AFTER_QUALIFICATION_MOD_DIRECTORY_CREATION",
		"AFTER_FIRST_MOD_FILE",
		"AFTER_QUALIFICATION_MOD_EXTRACTION",
		"AFTER_QUALIFICATION_PROFILE_CLONE",
		"AFTER_ACTIVATION_MODLIST_WRITE",
		"VALIDATION_FAILURE",
		"SIMULATED_PROCESS_INTERRUPTION",
		"ROLLBACK_INTERRUPTION",
	}
	if len(report.Scenarios) != len(expectedScenarios) {
		return Result{}, activation.ActivationFailureMatrixReport{}, errors.New("RC5 accepted scenario list length mismatch")
	}
	recover := map[string]bool{}
	for _, x := range lock.Expected.RecoveryScenarios {
		recover[x] = true
	}
	for i, s := range report.Scenarios {
		if string(s.Scenario) != expectedScenarios[i] || !s.ExpectedFailure || !s.InjectedFailure || s.TransactionResult != "EXPECTED_FAILURE_ROLLED_BACK" || !s.RollbackSucceeded || !s.QualificationModRemoved || !s.QualificationProfileRemoved || !s.RecoveryJournalRemoved || !s.FormalProfileUnchanged || !s.OverwriteUnchanged || !s.ModsInventoryUnchanged || !s.MO2WriteSetWithinAllowed || !s.SourceArchiveIdentityStable || s.FormalProfileWriteAttempted || s.ProductionModActivationAuthorized || s.LootCandidateSortExecuted || s.LoadOrderApplied || s.CloudCallsMade {
			return Result{}, activation.ActivationFailureMatrixReport{}, fmt.Errorf("RC5 scenario safety/result mismatch: %s", s.Scenario)
		}
		if s.RecoveryUsed != recover[string(s.Scenario)] {
			return Result{}, activation.ActivationFailureMatrixReport{}, fmt.Errorf("RC5 scenario recovery-use mismatch: %s", s.Scenario)
		}
		if !strings.EqualFold(s.BeforeFormalProfileSHA256, lock.Expected.FormalProfileSHA256) || !strings.EqualFold(s.AfterFormalProfileSHA256, lock.Expected.FormalProfileSHA256) || !strings.EqualFold(s.BeforeOverwriteSHA256, lock.Expected.OverwriteSHA256) || !strings.EqualFold(s.AfterOverwriteSHA256, lock.Expected.OverwriteSHA256) || !strings.EqualFold(s.BeforeModsTopLevelSHA256, lock.Expected.ModsInventorySHA256) || !strings.EqualFold(s.AfterModsTopLevelSHA256, lock.Expected.ModsInventorySHA256) {
			return Result{}, activation.ActivationFailureMatrixReport{}, fmt.Errorf("RC5 scenario protected-target digest mismatch: %s", s.Scenario)
		}
	}

	buildOK, sumsOK, err := verifyReleaseCheckpoint(root, lock.ReleaseCheckpoint)
	if err != nil {
		return Result{}, activation.ActivationFailureMatrixReport{}, err
	}
	out := Result{
		Passed: true, Classification: lock.Classification, AcceptedCandidate: lock.AcceptedCandidate,
		EvidenceSHA256: strings.ToUpper(h.SHA256), EvidenceSizeBytes: info.Size(), ManifestFilesVerified: len(mf.Files),
		BuildCheckpointVerified: buildOK, FinalSumsVerified: sumsOK, ScenarioCount: report.ScenarioCount,
		ScenariosPassed: report.ScenariosPassed, RecoveryUsedScenarios: report.RecoveryUsedScenarios,
		ProtectedTargetsUnchanged: true, ProductionActivationAuthorized: false,
	}
	return out, report, nil
}

func verifyPackageLocalFile(root, rel, filename string, size int64, sha string) (string, os.FileInfo, hashx.StableFileResult, error) {
	clean := filepath.Clean(rel)
	slash := filepath.ToSlash(clean)
	if filepath.IsAbs(rel) || slash == ".." || strings.HasPrefix(slash, "../") || filepath.Base(clean) != filename {
		return "", nil, hashx.StableFileResult{}, errors.New("path is not package-local")
	}
	rootAbs, err := filepath.Abs(root)
	if err != nil {
		return "", nil, hashx.StableFileResult{}, err
	}
	path, err := filepath.Abs(filepath.Join(rootAbs, clean))
	if err != nil {
		return "", nil, hashx.StableFileResult{}, err
	}
	relBack, err := filepath.Rel(rootAbs, path)
	if err != nil || relBack == ".." || strings.HasPrefix(relBack, ".."+string(os.PathSeparator)) {
		return "", nil, hashx.StableFileResult{}, errors.New("path escaped package root")
	}
	info, err := os.Stat(path)
	if err != nil {
		return "", nil, hashx.StableFileResult{}, err
	}
	if !info.Mode().IsRegular() || info.Size() != size {
		return "", nil, hashx.StableFileResult{}, errors.New("size/type mismatch")
	}
	h, err := hashx.FileStable(path, 3)
	if err != nil {
		return "", nil, hashx.StableFileResult{}, err
	}
	if !strings.EqualFold(h.SHA256, sha) {
		return "", nil, hashx.StableFileResult{}, errors.New("SHA-256 mismatch")
	}
	return path, info, h, nil
}

func readEvidence(path string) (map[string][]byte, error) {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return nil, err
	}
	defer zr.Close()
	content := map[string][]byte{}
	seen := map[string]string{}
	for _, f := range zr.File {
		if f.FileInfo().IsDir() {
			continue
		}
		name := filepath.ToSlash(f.Name)
		if strings.HasPrefix(name, "/") || strings.Contains(name, ":") || strings.Contains(name, "\\") || strings.Contains(name, "../") || strings.HasPrefix(name, "../") {
			return nil, fmt.Errorf("unsafe RC5 acceptance evidence member: %s", name)
		}
		key := strings.ToLower(name)
		if prior, ok := seen[key]; ok {
			return nil, fmt.Errorf("duplicate RC5 evidence members: %s / %s", prior, name)
		}
		seen[key] = name
		if f.UncompressedSize64 > maxEvidenceMemberBytes {
			return nil, fmt.Errorf("oversized RC5 evidence member: %s", name)
		}
		rc, err := f.Open()
		if err != nil {
			return nil, err
		}
		b, err := io.ReadAll(io.LimitReader(rc, maxEvidenceMemberBytes+1))
		cerr := rc.Close()
		if err != nil {
			return nil, err
		}
		if cerr != nil {
			return nil, cerr
		}
		if len(b) > maxEvidenceMemberBytes {
			return nil, fmt.Errorf("oversized RC5 evidence member after read: %s", name)
		}
		content[name] = b
	}
	return content, nil
}

func verifyReleaseCheckpoint(root string, cp ReleaseCheckpoint) (bool, bool, error) {
	bpath, _, _, err := verifyPackageLocalFile(root, cp.BuildValidationRelativePath, filepath.Base(cp.BuildValidationRelativePath), cp.BuildValidationSizeBytes, cp.BuildValidationSHA256)
	if err != nil {
		return false, false, fmt.Errorf("RC5 build checkpoint: %w", err)
	}
	bdata, err := jsonx.ReadFileBytes(bpath, 4*1024*1024)
	if err != nil {
		return false, false, err
	}
	if err := jsonx.ValidateUniqueObjectKeys(bdata, true); err != nil {
		return false, false, fmt.Errorf("RC5 build checkpoint duplicate/ambiguous JSON keys: %w", err)
	}
	var b buildValidation
	// The build-validation file is an exact-SHA-pinned historical artifact. Decode
	// only the semantic projection needed by this checkpoint while still
	// rejecting duplicate/case-folded keys above. This avoids coupling RC6 to
	// every informational field in the historical RC5 validation schema.
	if err := jsonx.DecodeOne(bdata, &b, false); err != nil {
		return false, false, err
	}
	if b.SchemaVersion != "modops.v450-rc5-build-validation.v1" || b.Version != "0.2.0-preview.4.5.0.rc.5" || b.Product != "Skyrim ModOps TW v4.5.0 RC5 Activation Failure-Injection + Recovery Qualification" || b.Phase != "ACTIVATION_FAILURE_INJECTION_RECOVERY_QUALIFICATION" || !b.Passed || b.ChecksTotal != 769 || b.ChecksPassed != 769 || b.ChecksFailed != 0 || b.WindowsTarget.WindowsTargetAcceptanceClaimed {
		return false, false, errors.New("RC5 build validation semantic checkpoint mismatch")
	}
	if b.Artifacts.Delivery.SizeBytes != cp.DeliverySizeBytes || !strings.EqualFold(b.Artifacts.Delivery.SHA256, cp.DeliverySHA256) || b.Artifacts.Win64.SizeBytes != cp.Win64SizeBytes || !strings.EqualFold(b.Artifacts.Win64.SHA256, cp.Win64SHA256) || b.Artifacts.Source.SizeBytes != cp.SourceSizeBytes || !strings.EqualFold(b.Artifacts.Source.SHA256, cp.SourceSHA256) || b.Executable.SizeBytes != cp.ExecutableSizeBytes || !strings.EqualFold(b.Executable.SHA256, cp.ExecutableSHA256) {
		return false, false, errors.New("RC5 build artifact checkpoint mismatch")
	}
	spath, _, _, err := verifyPackageLocalFile(root, cp.FinalSumsRelativePath, filepath.Base(cp.FinalSumsRelativePath), cp.FinalSumsSizeBytes, cp.FinalSumsSHA256)
	if err != nil {
		return false, false, fmt.Errorf("RC5 final sums checkpoint: %w", err)
	}
	f, err := os.Open(spath)
	if err != nil {
		return false, false, err
	}
	defer f.Close()
	sums := map[string]string{}
	sc := bufio.NewScanner(f)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" {
			continue
		}
		parts := strings.SplitN(line, "  ", 2)
		if len(parts) != 2 {
			return false, false, errors.New("invalid RC5 final sums line")
		}
		sums[parts[1]] = strings.ToUpper(parts[0])
	}
	if err := sc.Err(); err != nil {
		return false, false, err
	}
	expected := map[string]string{
		"Skyrim-ModOps-TW-v0.2.0-preview.4.5.0.rc.5-Desktop-test-Delivery.zip":                                      cp.DeliverySHA256,
		"Skyrim-ModOps-TW-v0.2.0-preview.4.5.0.rc.5-Activation-Failure-Injection-Recovery-Qualification-Win64.zip":  cp.Win64SHA256,
		"Skyrim-ModOps-TW-v0.2.0-preview.4.5.0.rc.5-Activation-Failure-Injection-Recovery-Qualification-Source.zip": cp.SourceSHA256,
		"Skyrim-ModOps-TW-v4.5.0-RC5-Build-Validation.json":                                                         cp.BuildValidationSHA256,
	}
	for n, h := range expected {
		if !strings.EqualFold(sums[n], h) {
			return false, false, fmt.Errorf("RC5 final sums missing/mismatch: %s", n)
		}
	}
	return true, true, nil
}

func RecoveryScenarioSet(lock Lock) []string {
	out := append([]string(nil), lock.Expected.RecoveryScenarios...)
	sort.Strings(out)
	return out
}
