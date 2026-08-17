package regression

import (
	"archive/zip"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/hashx"
)

const (
	RC17ArtifactRelative = "fixtures/rc17/ModOps-RC17-Supervisor-Self-Validation-20260815-081356.973.zip"
	RC17ArtifactSHA256   = "2BE446979DD753CBA190236BCDA291B39C1BED92E155241AEACE5B444D0FF33D"
	RC17ArtifactSize     = int64(16214)
)

// VerifyRC17WindowsE2E pins the first target-Windows end-to-end PASS for the sidecar.
func VerifyRC17WindowsE2E(root string) error {
	lockPath := filepath.Join(root, "fixtures", "rc17", "windows-self-validation-lock.json")
	lockData, err := os.ReadFile(lockPath)
	if err != nil {
		return fmt.Errorf("RC17 Windows E2E lock missing: %w", err)
	}
	var lock struct {
		AcceptedVersion string `json:"accepted_version"`
		Artifact        struct {
			Filename string `json:"filename"`
			Size     int64  `json:"size_bytes"`
			SHA256   string `json:"sha256"`
		} `json:"artifact"`
		AcceptedResult struct {
			Decision                 string `json:"decision"`
			DecisionClass            string `json:"decision_class"`
			ProtectedUnchanged       bool   `json:"protected_unchanged"`
			CurrentWorkInterference  bool   `json:"current_work_interference"`
			CodexAutomaticInvocation bool   `json:"codex_automatic_invocation"`
			FormalWriteAttempted     bool   `json:"formal_write_attempted"`
		} `json:"accepted_result"`
	}
	if err := json.Unmarshal(lockData, &lock); err != nil {
		return err
	}
	if lock.AcceptedVersion != "0.2.0-preview.4.3.0.rc.17" || lock.Artifact.Filename != filepath.Base(RC17ArtifactRelative) || lock.Artifact.Size != RC17ArtifactSize || !strings.EqualFold(lock.Artifact.SHA256, RC17ArtifactSHA256) {
		return fmt.Errorf("RC17 Windows E2E lock identity mismatch")
	}
	if lock.AcceptedResult.Decision != "PASS" || lock.AcceptedResult.DecisionClass != "DETERMINISTIC_PASS" || !lock.AcceptedResult.ProtectedUnchanged || lock.AcceptedResult.CurrentWorkInterference || lock.AcceptedResult.CodexAutomaticInvocation || lock.AcceptedResult.FormalWriteAttempted {
		return fmt.Errorf("RC17 Windows E2E lock safety mismatch")
	}
	path := filepath.Join(root, filepath.FromSlash(RC17ArtifactRelative))
	info, err := os.Stat(path)
	if err != nil {
		return fmt.Errorf("RC17 Windows E2E fixture missing: %w", err)
	}
	if info.Size() != RC17ArtifactSize {
		return fmt.Errorf("RC17 Windows E2E fixture size mismatch: %d", info.Size())
	}
	got, err := hashx.File(path)
	if err != nil {
		return err
	}
	if !strings.EqualFold(got, RC17ArtifactSHA256) {
		return fmt.Errorf("RC17 Windows E2E fixture SHA-256 mismatch: %s", got)
	}

	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	required := map[string]bool{
		"pipeline-decision.json": false,
		"pipeline-report.json":   false,
		"protected-before.json":  false,
		"protected-after.json":   false,
		"read-only-review.json":  false,
	}
	var decision struct {
		Decision                 string `json:"decision"`
		DecisionClass            string `json:"decision_class"`
		Passed                   bool   `json:"passed"`
		CodexArbitrationRequired bool   `json:"codex_arbitration_required"`
		CodexAutomaticInvocation bool   `json:"codex_automatic_invocation"`
	}
	var report struct {
		ProtectedUnchanged      bool `json:"protected_unchanged"`
		CurrentWorkInterference bool `json:"current_work_interference"`
		FormalWriteAttempted    bool `json:"formal_write_attempted"`
		CodexInvoked            bool `json:"codex_invoked"`
	}
	for _, f := range zr.File {
		if _, ok := required[f.Name]; !ok {
			continue
		}
		required[f.Name] = true
		rc, err := f.Open()
		if err != nil {
			return err
		}
		data, err := io.ReadAll(io.LimitReader(rc, 8*1024*1024))
		rc.Close()
		if err != nil {
			return err
		}
		switch f.Name {
		case "pipeline-decision.json":
			if err := json.Unmarshal(data, &decision); err != nil {
				return err
			}
		case "pipeline-report.json":
			if err := json.Unmarshal(data, &report); err != nil {
				return err
			}
		}
	}
	for name, found := range required {
		if !found {
			return fmt.Errorf("RC17 Windows E2E fixture missing entry: %s", name)
		}
	}
	if decision.Decision != "PASS" || decision.DecisionClass != "DETERMINISTIC_PASS" || !decision.Passed || decision.CodexArbitrationRequired || decision.CodexAutomaticInvocation {
		return fmt.Errorf("RC17 Windows E2E decision mismatch: %+v", decision)
	}
	if !report.ProtectedUnchanged || report.CurrentWorkInterference || report.FormalWriteAttempted || report.CodexInvoked {
		return fmt.Errorf("RC17 Windows E2E safety mismatch: %+v", report)
	}
	return nil
}
