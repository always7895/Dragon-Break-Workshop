package rc5acceptance

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/modarchive"
)

const (
	ParentVersion = "0.2.0-preview.4.4.0.rc.5"

	ParentDeliveryFilename       = "Skyrim-ModOps-TW-v0.2.0-preview.4.4.0.rc.5-Desktop-test-Delivery.zip"
	ParentDeliverySize     int64 = 125603407
	ParentDeliverySHA256         = "DF09BA3521C3613526302B22921537B09EF0125D9D6766C80ADF73BE8AF60551"

	ParentRuntimeFilename       = "Skyrim-ModOps-TW-v0.2.0-preview.4.4.0.rc.5-Real-MO2-Failure-Injection-Recovery-Qualification-Win64.zip"
	ParentRuntimeSize     int64 = 124555176
	ParentRuntimeSHA256         = "8EA828AD2C4D612811FAB1F0C270C17C2763318009AA7D78AB599B1805C34C31"

	ParentSourceFilename       = "Skyrim-ModOps-TW-v0.2.0-preview.4.4.0.rc.5-Real-MO2-Failure-Injection-Recovery-Qualification-Source.zip"
	ParentSourceSize     int64 = 1056288
	ParentSourceSHA256         = "DEA45DE35735A65DF3C2F3FBFB1300E8845811A3E154E8E1AD05DDEE4AF965CB"

	ParentExecutableSize   int64 = 8696832
	ParentExecutableSHA256       = "0CADDCE5C03C7461C125FB677958452ABD638EF19FC87E70CF7B434773B445F3"

	BuildValidationFilename       = "Skyrim-ModOps-TW-v4.4.0-RC5-Build-Validation.json"
	BuildValidationSize     int64 = 6686
	BuildValidationSHA256         = "FED58B0FBE8647CA888A9FAC1948EC64BB8DCBBD3676421845232F9652EBA22D"

	FinalSumsFilename       = "Skyrim-ModOps-TW-v4.4.0-RC5-FINAL-SHA256SUMS.txt"
	FinalSumsSize     int64 = 1319
	FinalSumsSHA256         = "3672168E26E123C4AB61B225638080257953ED1842CDBEBA44D2EA626AB2FCB3"

	AcceptanceFilename       = "ModOps-v440-RC5-Real-MO2-Failure-Injection-20260816-143704.226.zip"
	AcceptanceSize     int64 = 12964
	AcceptanceSHA256         = "0456D5ED9BF73C1C30D35874E368E06F6E5F4C59694CDEA95E4AC97D11F18FAE"

	AcceptedFormalProfileDigest = "0415628AB73C03A0A7E6A0B1544E3CE8836B5CF9B0438FDE372B8DD54FC8800A"
	AcceptedOverwriteDigest     = "C618818B9879FAD3DA663AA7449A7D278624FF7504022FCC58B84AA911E52BA7"
	AcceptedModsInventoryDigest = "A0E8566005EB9F0D94D776A052EA48BE3CAEDD99B2C753F25213D81BCD6011FA"
	AcceptedArchiveSHA256       = "C5B958481464A367086F3C958657D50517F9DC1F0A9464BA3D5F079BC7DB51AF"
)

type Result struct {
	Passed                          bool   `json:"passed"`
	ParentVersion                   string `json:"parent_version"`
	ParentDeliverySHA256            string `json:"parent_delivery_sha256"`
	ParentRuntimeSHA256             string `json:"parent_runtime_sha256"`
	ParentSourceSHA256              string `json:"parent_source_sha256"`
	ParentExecutableSHA256          string `json:"parent_executable_sha256"`
	BuildValidationSHA256           string `json:"build_validation_sha256"`
	FinalSumsSHA256                 string `json:"final_sums_sha256"`
	AcceptanceEvidenceSHA256        string `json:"acceptance_evidence_sha256"`
	ScenarioCount                   int    `json:"scenario_count"`
	ScenariosPassed                 int    `json:"scenarios_passed"`
	RecoveryUsedScenarios           int    `json:"recovery_used_scenarios"`
	ProtectedTargetsUnchanged       bool   `json:"protected_targets_unchanged"`
	AllExpectedFailuresRolledBack   bool   `json:"all_expected_failures_rolled_back"`
	AllWriteSetsWithinAllowed       bool   `json:"all_write_sets_within_allowed"`
	AllSourceIdentitiesStable       bool   `json:"all_source_identities_stable"`
	CanaryArtifactsRemoved          bool   `json:"canary_artifacts_removed"`
	RecoveryJournalsRemoved         bool   `json:"recovery_journals_removed"`
	RealMO2WriteAttempted           bool   `json:"real_mo2_write_attempted"`
	PermanentModInstallAttempted    bool   `json:"permanent_mod_install_attempted"`
	FormalProfileWriteAttempted     bool   `json:"formal_profile_write_attempted"`
	CloudCallsMade                  bool   `json:"cloud_calls_made"`
	CompactCheckpointRepresentation bool   `json:"compact_checkpoint_representation"`
}

type buildValidation struct {
	Version      string `json:"version"`
	Passed       bool   `json:"passed"`
	ChecksTotal  int    `json:"checks_total"`
	ChecksPassed int    `json:"checks_passed"`
	ChecksFailed int    `json:"checks_failed"`
	Artifacts    struct {
		Delivery struct {
			Filename  string `json:"filename"`
			SizeBytes int64  `json:"size_bytes"`
			SHA256    string `json:"sha256"`
		} `json:"delivery"`
		Win64 struct {
			Filename  string `json:"filename"`
			SizeBytes int64  `json:"size_bytes"`
			SHA256    string `json:"sha256"`
		} `json:"win64"`
		Source struct {
			Filename  string `json:"filename"`
			SizeBytes int64  `json:"size_bytes"`
			SHA256    string `json:"sha256"`
		} `json:"source"`
		Executable struct {
			SizeBytes int64  `json:"size_bytes"`
			SHA256    string `json:"sha256"`
			Go        string `json:"go"`
			CGO       int    `json:"cgo"`
		} `json:"executable"`
	} `json:"artifacts"`
}

func Verify(root string) (Result, error) {
	out := Result{
		ParentVersion:                   ParentVersion,
		ParentDeliverySHA256:            ParentDeliverySHA256,
		ParentRuntimeSHA256:             ParentRuntimeSHA256,
		ParentSourceSHA256:              ParentSourceSHA256,
		ParentExecutableSHA256:          ParentExecutableSHA256,
		BuildValidationSHA256:           BuildValidationSHA256,
		FinalSumsSHA256:                 FinalSumsSHA256,
		AcceptanceEvidenceSHA256:        AcceptanceSHA256,
		CompactCheckpointRepresentation: true,
	}

	releaseDir := filepath.Join(root, "fixtures", "v440-rc5", "release")
	buildPath := filepath.Join(releaseDir, BuildValidationFilename)
	if err := verifyFile(buildPath, BuildValidationSize, BuildValidationSHA256); err != nil {
		return out, fmt.Errorf("RC5 build validation checkpoint: %w", err)
	}
	sumsPath := filepath.Join(releaseDir, FinalSumsFilename)
	if err := verifyFile(sumsPath, FinalSumsSize, FinalSumsSHA256); err != nil {
		return out, fmt.Errorf("RC5 final sums checkpoint: %w", err)
	}
	var build buildValidation
	raw, err := os.ReadFile(buildPath)
	if err != nil {
		return out, err
	}
	if err := json.Unmarshal(raw, &build); err != nil {
		return out, err
	}
	if build.Version != ParentVersion || !build.Passed || build.ChecksTotal != 36 || build.ChecksPassed != 36 || build.ChecksFailed != 0 {
		return out, errors.New("RC5 build-validation semantic contract mismatch")
	}
	if build.Artifacts.Delivery.Filename != ParentDeliveryFilename || build.Artifacts.Delivery.SizeBytes != ParentDeliverySize || !strings.EqualFold(build.Artifacts.Delivery.SHA256, ParentDeliverySHA256) ||
		build.Artifacts.Win64.Filename != ParentRuntimeFilename || build.Artifacts.Win64.SizeBytes != ParentRuntimeSize || !strings.EqualFold(build.Artifacts.Win64.SHA256, ParentRuntimeSHA256) ||
		build.Artifacts.Source.Filename != ParentSourceFilename || build.Artifacts.Source.SizeBytes != ParentSourceSize || !strings.EqualFold(build.Artifacts.Source.SHA256, ParentSourceSHA256) ||
		build.Artifacts.Executable.SizeBytes != ParentExecutableSize || !strings.EqualFold(build.Artifacts.Executable.SHA256, ParentExecutableSHA256) ||
		build.Artifacts.Executable.Go != "go1.26.5" || build.Artifacts.Executable.CGO != 0 {
		return out, errors.New("RC5 release artifact identity mismatch")
	}
	sums, err := os.ReadFile(sumsPath)
	if err != nil {
		return out, err
	}
	requiredSums := map[string]string{
		ParentDeliveryFilename:  ParentDeliverySHA256,
		ParentRuntimeFilename:   ParentRuntimeSHA256,
		ParentSourceFilename:    ParentSourceSHA256,
		BuildValidationFilename: BuildValidationSHA256,
	}
	if err := verifySumsText(string(sums), requiredSums); err != nil {
		return out, err
	}

	evidence := filepath.Join(root, "fixtures", "v440-rc5", "windows", AcceptanceFilename)
	if err := verifyFile(evidence, AcceptanceSize, AcceptanceSHA256); err != nil {
		return out, fmt.Errorf("RC5 Windows acceptance evidence: %w", err)
	}
	zr, err := zip.OpenReader(evidence)
	if err != nil {
		return out, err
	}
	defer zr.Close()
	files := zipFiles(zr.File)
	if err := verifyManifest(files, 5); err != nil {
		return out, err
	}
	var report modarchive.RealMO2FailureMatrixReport
	if err := decode(files, "real-mo2-failure-injection.json", &report); err != nil {
		return out, err
	}
	var accepted modarchive.TargetPreflightReport
	if err := decode(files, "accepted-rc2-target-preflight.json", &accepted); err != nil {
		return out, err
	}
	var acceptedRC4 modarchive.RealMO2CanaryReport
	if err := decode(files, "accepted-rc4-real-mo2-canary.json", &acceptedRC4); err != nil {
		return out, err
	}
	var plan modarchive.Plan
	if err := decode(files, "install-plan.json", &plan); err != nil {
		return out, err
	}

	if !report.Passed || report.ScenarioCount != 8 || report.ScenariosPassed != 8 || len(report.Scenarios) != 8 ||
		!report.AllExpectedFailuresRolledBack || !report.AllTargetPreflightLocksMatched ||
		!report.AllMO2WriteSetsWithinAllowed || !report.AllSourceIdentitiesStable ||
		!report.AllCanaryArtifactsRemoved || !report.AllRecoveryJournalsRemoved ||
		!report.AllProtectedTargetsUnchanged || !report.AllBlockedProcessInventoriesZero ||
		!report.RealMO2WriteAttempted || report.RealMO2WriteScope != "DISPOSABLE_CANARY_ONLY" ||
		report.PermanentModInstallAttempted || report.FormalProfileWriteAttempted || report.CloudCallsMade {
		return out, errors.New("RC5 Windows failure-matrix semantic contract mismatch")
	}
	recoveryCount := 0
	expected := modarchive.RealFailurePoints()
	for i, s := range report.Scenarios {
		if s.Scenario != string(expected[i]) || !s.ExpectedFailure || !s.InjectedFailure ||
			s.TransactionResult != "EXPECTED_FAILURE_ROLLED_BACK" || !s.TargetPreflightLockMatched ||
			!s.PackageLocalArchiveOnly || !s.MO2WriteSetWithinAllowed || !s.SourceIdentityStable ||
			!s.RollbackSucceeded || !s.CanaryModRemoved || !s.CanaryProfileRemoved ||
			!s.RecoveryJournalRemoved || !s.FormalProfileUnchanged || !s.OverwriteUnchanged ||
			!s.ModsTopLevelInventoryUnchanged || len(s.BlockedProcessesBefore) != 0 || len(s.BlockedProcessesAfter) != 0 ||
			!s.RealMO2WriteAttempted || s.RealMO2WriteScope != "DISPOSABLE_CANARY_ONLY" ||
			s.PermanentModInstallAttempted || s.FormalProfileWriteAttempted || s.CloudCallsMade {
			return out, fmt.Errorf("RC5 scenario %d semantic contract mismatch: %s", i+1, s.Scenario)
		}
		if !strings.EqualFold(s.BeforeFormalProfileSHA256, AcceptedFormalProfileDigest) || !strings.EqualFold(s.AfterFormalProfileSHA256, AcceptedFormalProfileDigest) ||
			!strings.EqualFold(s.BeforeOverwriteSHA256, AcceptedOverwriteDigest) || !strings.EqualFold(s.AfterOverwriteSHA256, AcceptedOverwriteDigest) ||
			!strings.EqualFold(s.BeforeModsTopLevelSHA256, AcceptedModsInventoryDigest) || !strings.EqualFold(s.AfterModsTopLevelSHA256, AcceptedModsInventoryDigest) ||
			!strings.EqualFold(s.Archive.SHA256, AcceptedArchiveSHA256) || !s.Archive.Stable ||
			!modarchive.SameInstallPlan(s.InstallPlan, plan) {
			return out, fmt.Errorf("RC5 scenario %d identity mismatch: %s", i+1, s.Scenario)
		}
		if s.RecoveryUsed {
			recoveryCount++
		}
	}
	if recoveryCount != 2 || !report.Scenarios[6].RecoveryUsed || !report.Scenarios[7].RecoveryUsed {
		return out, errors.New("RC5 recovery usage contract mismatch")
	}
	if !accepted.Passed || !acceptedRC4.Passed || !acceptedRC4.RollbackSucceeded ||
		!modarchive.SameContentIdentity(accepted.Archive, acceptedRC4.Archive) ||
		!modarchive.SameInstallPlan(accepted.InstallPlan, plan) ||
		!modarchive.SameInstallPlan(acceptedRC4.InstallPlan, plan) {
		return out, errors.New("RC5 embedded accepted-target lineage mismatch")
	}

	out.Passed = true
	out.ScenarioCount = report.ScenarioCount
	out.ScenariosPassed = report.ScenariosPassed
	out.RecoveryUsedScenarios = recoveryCount
	out.ProtectedTargetsUnchanged = report.AllProtectedTargetsUnchanged
	out.AllExpectedFailuresRolledBack = report.AllExpectedFailuresRolledBack
	out.AllWriteSetsWithinAllowed = report.AllMO2WriteSetsWithinAllowed
	out.AllSourceIdentitiesStable = report.AllSourceIdentitiesStable
	out.CanaryArtifactsRemoved = report.AllCanaryArtifactsRemoved
	out.RecoveryJournalsRemoved = report.AllRecoveryJournalsRemoved
	out.RealMO2WriteAttempted = report.RealMO2WriteAttempted
	out.PermanentModInstallAttempted = report.PermanentModInstallAttempted
	out.FormalProfileWriteAttempted = report.FormalProfileWriteAttempted
	out.CloudCallsMade = report.CloudCallsMade
	return out, nil
}

func ReadAcceptedTargetReport(root string) (modarchive.TargetPreflightReport, error) {
	var out modarchive.TargetPreflightReport
	raw, err := readNamed(filepath.Join(root, "fixtures", "v440-rc5", "windows", AcceptanceFilename), "accepted-rc2-target-preflight.json", 8<<20)
	if err != nil {
		return out, err
	}
	return out, json.Unmarshal(raw, &out)
}

func ReadAcceptedFailureMatrix(root string) (modarchive.RealMO2FailureMatrixReport, error) {
	var out modarchive.RealMO2FailureMatrixReport
	raw, err := readNamed(filepath.Join(root, "fixtures", "v440-rc5", "windows", AcceptanceFilename), "real-mo2-failure-injection.json", 16<<20)
	if err != nil {
		return out, err
	}
	return out, json.Unmarshal(raw, &out)
}

func ReadAcceptedPlan(root string) (modarchive.Plan, error) {
	var out modarchive.Plan
	raw, err := readNamed(filepath.Join(root, "fixtures", "v440-rc5", "windows", AcceptanceFilename), "install-plan.json", 4<<20)
	if err != nil {
		return out, err
	}
	return out, json.Unmarshal(raw, &out)
}

func verifySumsText(text string, required map[string]string) error {
	found := map[string]string{}
	for _, line := range strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n") {
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		parts := strings.SplitN(line, "  ", 2)
		if len(parts) != 2 || len(parts[0]) != 64 {
			return fmt.Errorf("invalid FINAL-SHA256SUMS line: %q", line)
		}
		found[parts[1]] = strings.ToUpper(parts[0])
	}
	for name, sha := range required {
		if !strings.EqualFold(found[name], sha) {
			return fmt.Errorf("FINAL-SHA256SUMS mismatch for %s", name)
		}
	}
	return nil
}

func verifyFile(path string, size int64, sha string) error {
	abs, info, err := filex.RequireRegular(path)
	if err != nil {
		return err
	}
	if info.Size() != size {
		return fmt.Errorf("size mismatch: got %d want %d", info.Size(), size)
	}
	got, err := hashx.File(abs)
	if err != nil {
		return err
	}
	if !strings.EqualFold(got, sha) {
		return fmt.Errorf("SHA-256 mismatch: %s", got)
	}
	return nil
}

func zipFiles(in []*zip.File) map[string]*zip.File {
	out := map[string]*zip.File{}
	for _, f := range in {
		out[strings.ReplaceAll(f.Name, "\\", "/")] = f
	}
	return out
}

func verifyManifest(files map[string]*zip.File, expected int) error {
	mf := files["ARTIFACT-MANIFEST.json"]
	if mf == nil {
		return errors.New("ARTIFACT-MANIFEST.json missing")
	}
	raw, err := readZip(mf, 1<<20)
	if err != nil {
		return err
	}
	var m struct {
		Files []struct {
			Path   string `json:"path"`
			SHA256 string `json:"sha256"`
			Size   int64  `json:"size"`
		} `json:"files"`
	}
	if err := json.Unmarshal(raw, &m); err != nil {
		return err
	}
	if len(m.Files) != expected {
		return fmt.Errorf("manifest entries=%d want=%d", len(m.Files), expected)
	}
	for _, e := range m.Files {
		f := files[e.Path]
		if f == nil {
			return fmt.Errorf("manifest member missing: %s", e.Path)
		}
		data, err := readZip(f, e.Size+1)
		if err != nil {
			return err
		}
		if int64(len(data)) != e.Size || !strings.EqualFold(hashx.Bytes(data), e.SHA256) {
			return fmt.Errorf("manifest mismatch: %s", e.Path)
		}
	}
	return nil
}

func decode(files map[string]*zip.File, name string, out any) error {
	f := files[name]
	if f == nil {
		return fmt.Errorf("missing %s", name)
	}
	raw, err := readZip(f, 16<<20)
	if err != nil {
		return err
	}
	return json.Unmarshal(raw, out)
}

func readNamed(path, name string, limit int64) ([]byte, error) {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return nil, err
	}
	defer zr.Close()
	for _, f := range zr.File {
		if strings.ReplaceAll(f.Name, "\\", "/") == name {
			return readZip(f, limit)
		}
	}
	return nil, fmt.Errorf("zip member missing: %s", name)
}

func readZip(f *zip.File, limit int64) ([]byte, error) {
	rc, err := f.Open()
	if err != nil {
		return nil, err
	}
	defer rc.Close()
	return io.ReadAll(io.LimitReader(rc, limit))
}
