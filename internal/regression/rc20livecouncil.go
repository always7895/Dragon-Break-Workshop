package regression

import (
	"archive/zip"
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

type rc20LiveCouncilLock struct {
	SchemaVersion   string `json:"schema_version"`
	AcceptedVersion string `json:"accepted_version"`
	Artifacts       []struct {
		Kind     string `json:"kind"`
		Filename string `json:"filename"`
		Size     int64  `json:"size"`
		SHA256   string `json:"sha256"`
	} `json:"artifacts"`
	QualificationFailure struct {
		MatrixPassed                bool   `json:"matrix_passed"`
		ModesPassed                 int    `json:"modes_passed"`
		ModesTotal                  int    `json:"modes_total"`
		OneModelProblem             string `json:"one_model_problem"`
		ThreeModelProblem           string `json:"three_model_problem"`
		LocalInvocationWasAttempted bool   `json:"local_invocation_was_attempted"`
		TopLevelLiveLocalWasFalse   bool   `json:"top_level_live_local_was_false"`
		QwenError                   string `json:"qwen_error"`
		OrnithError                 string `json:"ornith_error"`
		GPTOSSError                 string `json:"gpt_oss_error"`
	} `json:"qualification_failure"`
	RC21RequiredFix struct {
		StructuredJSONSchema           bool `json:"structured_json_schema"`
		ReasoningOnlyOutputRejected    bool `json:"reasoning_only_output_rejected"`
		ValidReceiptCandidateSelection bool `json:"valid_receipt_candidate_selection"`
		TruthfulLiveLocalTelemetry     bool `json:"truthful_live_local_telemetry"`
		RequiredAdvisoryQuorumEnforced bool `json:"required_advisory_quorum_enforced"`
	} `json:"rc21_required_fix"`
}

// VerifyRC20WindowsLiveCouncilFailure pins the target-Windows RC20 matrix that
// proved local agents were invoked but strict receipts were not produced. RC21
// must keep this exact regression evidence so a future change cannot relabel the
// failure as a disabled provider or silently fall back to deterministic PASS.
func VerifyRC20WindowsLiveCouncilFailure(root string) error {
	lockPath := filepath.Join(root, "fixtures", "rc20", "windows-live-council-regression-lock.json")
	data, err := jsonx.ReadFileBytes(lockPath, 1<<20)
	if err != nil {
		return err
	}
	var lock rc20LiveCouncilLock
	if err := jsonx.DecodeOneUnique(data, &lock, true, true); err != nil {
		return err
	}
	if lock.SchemaVersion != "modops.rc20-windows-live-council-regression-lock.v1" || lock.AcceptedVersion != "0.2.0-preview.4.3.0.rc.20" {
		return errors.New("RC20 live-council regression lock identity mismatch")
	}
	if len(lock.Artifacts) != 4 || lock.QualificationFailure.MatrixPassed || lock.QualificationFailure.ModesPassed != 5 || lock.QualificationFailure.ModesTotal != 7 ||
		!lock.QualificationFailure.LocalInvocationWasAttempted || !lock.QualificationFailure.TopLevelLiveLocalWasFalse ||
		!lock.RC21RequiredFix.StructuredJSONSchema || !lock.RC21RequiredFix.ReasoningOnlyOutputRejected || !lock.RC21RequiredFix.ValidReceiptCandidateSelection ||
		!lock.RC21RequiredFix.TruthfulLiveLocalTelemetry || !lock.RC21RequiredFix.RequiredAdvisoryQuorumEnforced {
		return errors.New("RC20 live-council regression lock semantic mismatch")
	}

	var qualificationPath string
	seenKinds := map[string]bool{}
	for _, artifact := range lock.Artifacts {
		if artifact.Filename == "" || artifact.Size <= 0 || len(artifact.SHA256) != 64 || seenKinds[artifact.Kind] {
			return errors.New("RC20 live-council artifact metadata is invalid")
		}
		seenKinds[artifact.Kind] = true
		path := filepath.Join(root, "fixtures", "rc20", artifact.Filename)
		info, err := os.Stat(path)
		if err != nil {
			return err
		}
		if info.Size() != artifact.Size {
			return fmt.Errorf("RC20 %s artifact size mismatch", artifact.Kind)
		}
		h, err := hashx.File(path)
		if err != nil {
			return err
		}
		if !strings.EqualFold(h, artifact.SHA256) {
			return fmt.Errorf("RC20 %s artifact SHA-256 mismatch", artifact.Kind)
		}
		if err := verifyZIPCRC(path); err != nil {
			return fmt.Errorf("RC20 %s artifact ZIP verification: %w", artifact.Kind, err)
		}
		if artifact.Kind == "QUALIFICATION_MATRIX" {
			qualificationPath = path
		}
	}
	if qualificationPath == "" {
		return errors.New("RC20 qualification matrix fixture was not selected")
	}
	return verifyRC20QualificationSemantics(qualificationPath, lock)
}

func verifyRC20QualificationSemantics(path string, lock rc20LiveCouncilLock) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	reportData, err := readZIPEntry(zr.File, "rc20-qualification-matrix.json", 8<<20)
	if err != nil {
		return err
	}
	var report struct {
		Passed bool `json:"passed"`
		Modes  []struct {
			ID        string   `json:"id"`
			Passed    bool     `json:"passed"`
			LiveLocal bool     `json:"live_local"`
			Problems  []string `json:"problems"`
		} `json:"modes"`
	}
	if err := jsonx.DecodeOneUnique(reportData, &report, false, true); err != nil {
		return err
	}
	if report.Passed || len(report.Modes) != lock.QualificationFailure.ModesTotal {
		return errors.New("RC20 qualification matrix result mismatch")
	}
	passed := 0
	modes := map[string]struct {
		Passed    bool
		LiveLocal bool
		Problems  []string
	}{}
	for _, mode := range report.Modes {
		if mode.Passed {
			passed++
		}
		modes[mode.ID] = struct {
			Passed    bool
			LiveLocal bool
			Problems  []string
		}{mode.Passed, mode.LiveLocal, mode.Problems}
	}
	if passed != lock.QualificationFailure.ModesPassed {
		return errors.New("RC20 qualification passed-mode count mismatch")
	}
	one := modes["ONE_LOCAL_MODEL_SEQUENTIAL_ROLES"]
	three := modes["THREE_LOCAL_MODEL_COUNCIL"]
	if one.Passed || three.Passed || one.LiveLocal || three.LiveLocal || !containsString(one.Problems, lock.QualificationFailure.OneModelProblem) || !containsString(three.Problems, lock.QualificationFailure.ThreeModelProblem) {
		return errors.New("RC20 live-local top-level regression mismatch")
	}
	oneZIP, err := readZIPEntry(zr.File, "pipelines/one-local-model-sequential-roles.zip", 32<<20)
	if err != nil {
		return err
	}
	threeZIP, err := readZIPEntry(zr.File, "pipelines/three-local-model-council.zip", 32<<20)
	if err != nil {
		return err
	}
	if err := verifyRC20NestedCouncil(oneZIP, 3, map[string]int{lock.QualificationFailure.QwenError: 3}); err != nil {
		return fmt.Errorf("RC20 one-model nested pipeline: %w", err)
	}
	threeProblems := map[string]int{lock.QualificationFailure.GPTOSSError: 1}
	threeProblems[lock.QualificationFailure.QwenError]++
	threeProblems[lock.QualificationFailure.OrnithError]++
	if err := verifyRC20NestedCouncil(threeZIP, 3, threeProblems); err != nil {
		return fmt.Errorf("RC20 three-model nested pipeline: %w", err)
	}
	return nil
}

func verifyRC20NestedCouncil(data []byte, wantAttempted int, wantProblems map[string]int) error {
	zr, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return err
	}
	councilData, err := readZIPEntry(zr.File, "agent-council-result.json", 8<<20)
	if err != nil {
		return err
	}
	var council struct {
		AdvisoryReceipts int `json:"advisory_receipts_available"`
		Agents           []struct {
			ProviderClass   string   `json:"provider_class"`
			Attempted       bool     `json:"attempted"`
			LocalInvocation bool     `json:"local_invocation"`
			Receipt         any      `json:"receipt"`
			Problems        []string `json:"problems"`
		} `json:"agents"`
	}
	if err := jsonx.DecodeOneUnique(councilData, &council, false, true); err != nil {
		return err
	}
	attempted := 0
	counts := map[string]int{}
	for _, agent := range council.Agents {
		if agent.ProviderClass != "LOCAL" {
			continue
		}
		if agent.Attempted && agent.LocalInvocation {
			attempted++
		}
		for _, problem := range agent.Problems {
			counts[problem]++
		}
	}
	if attempted != wantAttempted || council.AdvisoryReceipts != 0 {
		return fmt.Errorf("local invocation/receipt mismatch: attempted=%d receipts=%d", attempted, council.AdvisoryReceipts)
	}
	for problem, want := range wantProblems {
		if counts[problem] != want {
			return fmt.Errorf("problem count mismatch for %q: got %d want %d", problem, counts[problem], want)
		}
	}
	return nil
}

func verifyZIPCRC(path string) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	seen := map[string]bool{}
	for _, f := range zr.File {
		if seen[f.Name] {
			return fmt.Errorf("duplicate ZIP entry: %s", f.Name)
		}
		seen[f.Name] = true
		rc, err := f.Open()
		if err != nil {
			return err
		}
		_, copyErr := io.Copy(io.Discard, rc)
		closeErr := rc.Close()
		if copyErr != nil {
			return copyErr
		}
		if closeErr != nil {
			return closeErr
		}
	}
	return nil
}

func readZIPEntry(files []*zip.File, name string, max int64) ([]byte, error) {
	for _, f := range files {
		if f.Name != name {
			continue
		}
		if int64(f.UncompressedSize64) > max {
			return nil, fmt.Errorf("ZIP entry exceeds bound: %s", name)
		}
		rc, err := f.Open()
		if err != nil {
			return nil, err
		}
		data, err := io.ReadAll(io.LimitReader(rc, max+1))
		closeErr := rc.Close()
		if err != nil {
			return nil, err
		}
		if closeErr != nil {
			return nil, closeErr
		}
		if int64(len(data)) > max {
			return nil, fmt.Errorf("ZIP entry exceeds bound: %s", name)
		}
		return data, nil
	}
	return nil, fmt.Errorf("ZIP entry missing: %s", name)
}

func containsString(values []string, target string) bool {
	for _, value := range values {
		if value == target {
			return true
		}
	}
	return false
}
