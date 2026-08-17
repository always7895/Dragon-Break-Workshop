package regression

import (
	"archive/zip"
	"bytes"
	"errors"
	"fmt"
	"io"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const finalLockSchema = "modops.final-acceptance-regression-lock.v4.3.1"

type finalEvidencePin struct {
	Size   int64  `json:"size"`
	SHA256 string `json:"sha256"`
}

type finalAcceptanceLock struct {
	SchemaVersion            string `json:"schema_version"`
	AcceptedReleaseVersion   string `json:"accepted_release_version"`
	AcceptedRuntimeCandidate string `json:"accepted_runtime_candidate"`
	AcceptedInstallerHotfix  string `json:"accepted_installer_hotfix"`
	PromotionMode            string `json:"promotion_mode"`
	FinalDelivery            struct {
		Filename string `json:"filename"`
		Size     int64  `json:"size"`
		SHA256   string `json:"sha256"`
	} `json:"final_delivery"`
	AcceptedRuntime struct {
		Filename string `json:"filename"`
		Size     int64  `json:"size"`
		SHA256   string `json:"sha256"`
	} `json:"accepted_runtime"`
	BundledEvidence          map[string]finalEvidencePin `json:"bundled_evidence"`
	RequiredMatrixModes      []string                    `json:"required_matrix_modes"`
	RequiredInstallerMarkers []string                    `json:"required_installer_markers"`
}

func VerifyFinalRC21Acceptance(root string) error {
	fixtureRoot := filepath.Join(root, "fixtures", "v430-final")
	lockPath := filepath.Join(fixtureRoot, "final-acceptance-lock.json")
	var lock finalAcceptanceLock
	if err := jsonx.ReadFile(lockPath, 1<<20, &lock, true); err != nil {
		return err
	}
	if lock.SchemaVersion != finalLockSchema || lock.AcceptedReleaseVersion != "0.2.0-preview.4.3.0" || lock.AcceptedRuntimeCandidate != "0.2.0-preview.4.3.0.rc.21" || lock.AcceptedInstallerHotfix != "installer.hf.1" || lock.PromotionMode != "EXACT_RC21_ACCEPTED_RUNTIME_BYTES_NO_REBUILD" {
		return errors.New("final RC21 acceptance lock identity mismatch")
	}
	if len(lock.BundledEvidence) < 6 {
		return errors.New("final RC21 acceptance lock has incomplete evidence")
	}
	for name, pin := range lock.BundledEvidence {
		clean, err := filex.ValidatePortableRelative(name)
		if err != nil || strings.Contains(clean, "/") {
			return fmt.Errorf("unsafe final evidence name: %s", name)
		}
		path := filepath.Join(fixtureRoot, clean)
		_, info, err := filex.RequireRegular(path)
		if err != nil {
			return err
		}
		if info.Size() != pin.Size {
			return fmt.Errorf("final evidence size mismatch: %s", name)
		}
		h, err := hashx.File(path)
		if err != nil || !strings.EqualFold(h, pin.SHA256) {
			return fmt.Errorf("final evidence SHA-256 mismatch: %s", name)
		}
	}
	if err := verifyFinalMatrix(filepath.Join(fixtureRoot, "ModOps-RC21-Qualification-Matrix-20260815-160854.736.zip"), lock.RequiredMatrixModes); err != nil {
		return err
	}
	if err := verifyFinalSupervisor(filepath.Join(fixtureRoot, "ModOps-RC21-Supervisor-Self-Validation-20260815-160939.701.zip")); err != nil {
		return err
	}
	if err := verifyFinalInstaller(filepath.Join(fixtureRoot, "ModOps-RC21-Installer-HF1-Evidence-20260815-173100.zip"), lock.RequiredInstallerMarkers); err != nil {
		return err
	}
	for _, name := range []string{"Skyrim-ModOps-TW-v4.3.0-Final-Accepted-RC21-Validation.json", "Skyrim-ModOps-TW-v4.3.0-Final-Accepted-RC21-Independent-Audit.json"} {
		var report struct {
			Passed       bool     `json:"passed"`
			ChecksPassed int      `json:"checks_passed"`
			ChecksTotal  int      `json:"checks_total"`
			Failures     []string `json:"failures"`
		}
		if err := jsonx.ReadFile(filepath.Join(fixtureRoot, name), 2<<20, &report, false); err != nil {
			return err
		}
		if !report.Passed || report.ChecksPassed != report.ChecksTotal || report.ChecksTotal <= 0 || len(report.Failures) != 0 {
			return fmt.Errorf("final acceptance report failed: %s", name)
		}
	}
	return nil
}

func verifyFinalMatrix(path string, required []string) error {
	data, err := readFinalZIPEntry(path, "rc21-qualification-matrix.json", 4<<20)
	if err != nil {
		return err
	}
	var report struct {
		Passed                    bool `json:"passed"`
		PackageProtectedUnchanged bool `json:"package_protected_unchanged"`
		CloudCallsMade            bool `json:"cloud_calls_made"`
		CredentialValuesRead      bool `json:"credential_values_read"`
		FormalWriteAttempted      bool `json:"formal_write_attempted"`
		CurrentWorkInterference   bool `json:"current_work_interference"`
		Modes                     []struct {
			ID                         string `json:"id"`
			Passed                     bool   `json:"passed"`
			LiveLocalReceiptCount      int    `json:"live_local_receipt_count"`
			IndependentModelIdentities int    `json:"independent_model_identities"`
			AdvisoryPassVotes          int    `json:"advisory_pass_votes"`
			RequiredAgreement          int    `json:"required_agreement"`
		} `json:"modes"`
	}
	if err := jsonx.DecodeOneUnique(data, &report, false, true); err != nil {
		return err
	}
	if !report.Passed || !report.PackageProtectedUnchanged || report.CloudCallsMade || report.CredentialValuesRead || report.FormalWriteAttempted || report.CurrentWorkInterference {
		return errors.New("final RC21 qualification matrix safety/result mismatch")
	}
	found := map[string]bool{}
	for _, mode := range report.Modes {
		if !mode.Passed {
			return fmt.Errorf("final RC21 matrix mode failed: %s", mode.ID)
		}
		found[mode.ID] = true
		if mode.ID == "THREE_LOCAL_MODEL_COUNCIL" && (mode.LiveLocalReceiptCount != 3 || mode.IndependentModelIdentities != 3 || mode.AdvisoryPassVotes < 2 || mode.RequiredAgreement != 2) {
			return errors.New("final RC21 three-model quorum evidence mismatch")
		}
	}
	for _, id := range required {
		if !found[id] {
			return fmt.Errorf("final RC21 matrix mode missing: %s", id)
		}
	}
	return nil
}

func verifyFinalSupervisor(path string) error {
	data, err := readFinalZIPEntry(path, "pipeline-report.json", 4<<20)
	if err != nil {
		return err
	}
	var report struct {
		ProtectedUnchanged       bool `json:"protected_unchanged"`
		CurrentWorkInterference  bool `json:"current_work_interference"`
		FormalWriteAttempted     bool `json:"formal_write_attempted"`
		ExceptionProviderInvoked bool `json:"exception_provider_invoked"`
		CodexInvoked             bool `json:"codex_invoked"`
		Decision                 struct {
			Decision    string `json:"decision"`
			Passed      bool   `json:"passed"`
			HardFailure bool   `json:"hard_failure"`
		} `json:"decision"`
	}
	if err := jsonx.DecodeOneUnique(data, &report, false, true); err != nil {
		return err
	}
	if !report.Decision.Passed || report.Decision.Decision != "PASS" || report.Decision.HardFailure || !report.ProtectedUnchanged || report.CurrentWorkInterference || report.FormalWriteAttempted || report.ExceptionProviderInvoked || report.CodexInvoked {
		return errors.New("final RC21 supervisor self-validation mismatch")
	}
	return nil
}

func verifyFinalInstaller(path string, markers []string) error {
	stdout, err := readFinalZIPEntry(path, "rc21-hf1-install-stdout.txt", 2<<20)
	if err != nil {
		return err
	}
	stderr, err := readFinalZIPEntry(path, "rc21-hf1-install-stderr.txt", 1<<20)
	if err != nil {
		return err
	}
	exit, err := readFinalZIPEntry(path, "rc21-hf1-install-exit-code.txt", 1024)
	if err != nil {
		return err
	}
	if strings.TrimSpace(string(exit)) != "0" || len(bytes.TrimSpace(stderr)) != 0 {
		return errors.New("final RC21 HF1 installer did not exit cleanly")
	}
	for _, marker := range markers {
		if !bytes.Contains(stdout, []byte(marker)) {
			return fmt.Errorf("final RC21 HF1 installer marker missing: %s", marker)
		}
	}
	return nil
}

func readFinalZIPEntry(path, name string, max int64) ([]byte, error) {
	r, err := zip.OpenReader(path)
	if err != nil {
		return nil, err
	}
	defer r.Close()
	var matches []*zip.File
	for _, entry := range r.File {
		if entry.Name == name {
			matches = append(matches, entry)
		}
	}
	if len(matches) != 1 {
		return nil, fmt.Errorf("ZIP entry %s count=%d", name, len(matches))
	}
	if int64(matches[0].UncompressedSize64) > max {
		return nil, fmt.Errorf("ZIP entry too large: %s", name)
	}
	rc, err := matches[0].Open()
	if err != nil {
		return nil, err
	}
	defer rc.Close()
	data, err := io.ReadAll(io.LimitReader(rc, max+1))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > max {
		return nil, fmt.Errorf("ZIP entry too large: %s", name)
	}
	return data, nil
}
