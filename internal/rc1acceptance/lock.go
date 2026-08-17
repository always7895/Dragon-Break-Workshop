package rc1acceptance

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
)

const (
	ParentFilename                  = "Skyrim-ModOps-TW-v0.2.0-preview.4.4.0.rc.1-Desktop-test-Delivery.zip"
	ParentSize                int64 = 15629350
	ParentSHA256                    = "DE7D1FC2438FEF6D0E65BA2A1D51AC2A3E533F10E40B85864446010A77EA30F0"
	AcceptedWin64SHA256             = "5E95D74B5164AFC25E6461CC7A538076F606AD9195B78BB118D51E40B81F2497"
	AcceptedSourceSHA256            = "4CB5CC26846D7C2094618F8768500D1B84F33A31EB810AF8E7E361AA52426D62"
	AcceptedExecutableSHA256        = "1403FF37396ED82133EB319C690F2A13D614B95D6AF5693C04E8A423975C487C"
	SyntheticEvidenceFilename       = "ModOps-v440-RC1-Synthetic-Canary-20260816-114044.439.zip"
	SyntheticEvidenceSize     int64 = 2706
	SyntheticEvidenceSHA256         = "BB4AA41636057C16F450B04EFE2825CF3898BBA74E9A3CA39D7EE365B4947458"
	FailureEvidenceFilename         = "ModOps-v440-RC1-Failure-Injection-20260816-114047.095.zip"
	FailureEvidenceSize       int64 = 3289
	FailureEvidenceSHA256           = "A93872A2B0FC299F0ACCC43B6CD0481986C1EF3385AFE3340B83CC55082E52FF"
)

type Result struct {
	Passed                  bool   `json:"passed"`
	ParentSHA256            string `json:"parent_sha256"`
	SyntheticEvidenceSHA256 string `json:"synthetic_evidence_sha256"`
	FailureEvidenceSHA256   string `json:"failure_evidence_sha256"`
	SyntheticResult         string `json:"synthetic_result"`
	FailureInjection        string `json:"failure_injection"`
}

func Verify(root string) (Result, error) {
	var out Result
	parent := filepath.Join(root, "parents", ParentFilename)
	if err := verifyFile(parent, ParentSize, ParentSHA256); err != nil {
		return out, fmt.Errorf("RC1 parent delivery: %w", err)
	}
	synth := filepath.Join(root, "fixtures", "v440-rc1", "windows", SyntheticEvidenceFilename)
	if err := verifyFile(synth, SyntheticEvidenceSize, SyntheticEvidenceSHA256); err != nil {
		return out, fmt.Errorf("RC1 synthetic evidence: %w", err)
	}
	fail := filepath.Join(root, "fixtures", "v440-rc1", "windows", FailureEvidenceFilename)
	if err := verifyFile(fail, FailureEvidenceSize, FailureEvidenceSHA256); err != nil {
		return out, fmt.Errorf("RC1 failure evidence: %w", err)
	}
	if err := verifyArtifactManifest(synth); err != nil {
		return out, fmt.Errorf("RC1 synthetic evidence manifest: %w", err)
	}
	if err := verifyArtifactManifest(fail); err != nil {
		return out, fmt.Errorf("RC1 failure evidence manifest: %w", err)
	}
	syntheticResult, err := verifySyntheticSemantics(synth)
	if err != nil {
		return out, err
	}
	failureResult, err := verifyFailureSemantics(fail)
	if err != nil {
		return out, err
	}
	out = Result{Passed: true, ParentSHA256: ParentSHA256, SyntheticEvidenceSHA256: SyntheticEvidenceSHA256, FailureEvidenceSHA256: FailureEvidenceSHA256, SyntheticResult: syntheticResult, FailureInjection: failureResult}
	return out, nil
}

func verifyFile(path string, size int64, expected string) error {
	abs, info, err := filex.RequireRegular(path)
	if err != nil {
		return err
	}
	if info.Size() != size {
		return fmt.Errorf("size mismatch: got %d want %d", info.Size(), size)
	}
	h, err := hashx.File(abs)
	if err != nil {
		return err
	}
	if strings.ToUpper(h) != expected {
		return fmt.Errorf("SHA-256 mismatch: %s", h)
	}
	return nil
}

func verifyArtifactManifest(path string) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	files := map[string]*zip.File{}
	for _, f := range zr.File {
		files[strings.ReplaceAll(f.Name, "\\", "/")] = f
	}
	mf := files["ARTIFACT-MANIFEST.json"]
	if mf == nil {
		return errors.New("ARTIFACT-MANIFEST.json missing")
	}
	raw, err := readZip(mf, 1<<20)
	if err != nil {
		return err
	}
	var man struct {
		Files []struct {
			Path   string `json:"path"`
			SHA256 string `json:"sha256"`
			Size   int64  `json:"size"`
		} `json:"files"`
	}
	if err := json.Unmarshal(raw, &man); err != nil {
		return err
	}
	for _, e := range man.Files {
		f := files[e.Path]
		if f == nil {
			return fmt.Errorf("manifest file missing: %s", e.Path)
		}
		data, err := readZip(f, e.Size+1)
		if err != nil {
			return err
		}
		if int64(len(data)) != e.Size {
			return fmt.Errorf("manifest size mismatch: %s", e.Path)
		}
		if strings.ToUpper(hashx.Bytes(data)) != strings.ToUpper(e.SHA256) {
			return fmt.Errorf("manifest hash mismatch: %s", e.Path)
		}
	}
	return nil
}

func verifySyntheticSemantics(path string) (string, error) {
	data, err := readNamed(path, "synthetic-canary-transaction.json", 2<<20)
	if err != nil {
		return "", err
	}
	var a struct {
		Passed                       bool `json:"passed"`
		RealMO2WriteAttempted        bool `json:"real_mo2_write_attempted"`
		PermanentModInstallAttempted bool `json:"permanent_mod_install_attempted"`
		FormalProfileWriteAttempted  bool `json:"formal_profile_write_attempted"`
		CloudCallsMade               bool `json:"cloud_calls_made"`
		Transactions                 []struct {
			TransactionResult      string `json:"transaction_result"`
			RollbackSucceeded      bool   `json:"rollback_succeeded"`
			SourceIdentityStable   bool   `json:"source_identity_stable"`
			ExactWriteSetMatch     bool   `json:"exact_write_set_match"`
			CanaryModRemoved       bool   `json:"canary_mod_removed"`
			CanaryProfileRemoved   bool   `json:"canary_profile_removed"`
			FormalProfileUnchanged bool   `json:"formal_profile_unchanged"`
			ExistingModsUnchanged  bool   `json:"existing_mods_unchanged"`
			OverwriteUnchanged     bool   `json:"overwrite_unchanged"`
		} `json:"transactions"`
	}
	if err := json.Unmarshal(data, &a); err != nil {
		return "", err
	}
	if !a.Passed || len(a.Transactions) != 1 || a.RealMO2WriteAttempted || a.PermanentModInstallAttempted || a.FormalProfileWriteAttempted || a.CloudCallsMade {
		return "", errors.New("RC1 synthetic top-level acceptance mismatch")
	}
	t := a.Transactions[0]
	if t.TransactionResult != "PASS_ROLLED_BACK" || !t.RollbackSucceeded || !t.SourceIdentityStable || !t.ExactWriteSetMatch || !t.CanaryModRemoved || !t.CanaryProfileRemoved || !t.FormalProfileUnchanged || !t.ExistingModsUnchanged || !t.OverwriteUnchanged {
		return "", errors.New("RC1 synthetic transaction acceptance mismatch")
	}
	return t.TransactionResult, nil
}

func verifyFailureSemantics(path string) (string, error) {
	data, err := readNamed(path, "failure-injection.json", 4<<20)
	if err != nil {
		return "", err
	}
	var a struct {
		Passed                       bool `json:"passed"`
		RealMO2WriteAttempted        bool `json:"real_mo2_write_attempted"`
		PermanentModInstallAttempted bool `json:"permanent_mod_install_attempted"`
		FormalProfileWriteAttempted  bool `json:"formal_profile_write_attempted"`
		CloudCallsMade               bool `json:"cloud_calls_made"`
		Transactions                 []struct {
			Scenario               string `json:"scenario"`
			TransactionResult      string `json:"transaction_result"`
			RollbackSucceeded      bool   `json:"rollback_succeeded"`
			SourceIdentityStable   bool   `json:"source_identity_stable"`
			ExactWriteSetMatch     bool   `json:"exact_write_set_match"`
			CanaryModRemoved       bool   `json:"canary_mod_removed"`
			CanaryProfileRemoved   bool   `json:"canary_profile_removed"`
			FormalProfileUnchanged bool   `json:"formal_profile_unchanged"`
			ExistingModsUnchanged  bool   `json:"existing_mods_unchanged"`
			OverwriteUnchanged     bool   `json:"overwrite_unchanged"`
		} `json:"transactions"`
	}
	if err := json.Unmarshal(data, &a); err != nil {
		return "", err
	}
	if !a.Passed || len(a.Transactions) != 8 || a.RealMO2WriteAttempted || a.PermanentModInstallAttempted || a.FormalProfileWriteAttempted || a.CloudCallsMade {
		return "", errors.New("RC1 failure-injection top-level acceptance mismatch")
	}
	seen := map[string]bool{}
	for _, t := range a.Transactions {
		if t.Scenario == "" || seen[t.Scenario] {
			return "", errors.New("RC1 failure scenario duplicate/empty")
		}
		seen[t.Scenario] = true
		if t.TransactionResult != "EXPECTED_FAILURE_ROLLED_BACK" || !t.RollbackSucceeded || !t.SourceIdentityStable || !t.ExactWriteSetMatch || !t.CanaryModRemoved || !t.CanaryProfileRemoved || !t.FormalProfileUnchanged || !t.ExistingModsUnchanged || !t.OverwriteUnchanged {
			return "", fmt.Errorf("RC1 failure scenario contract mismatch: %s", t.Scenario)
		}
	}
	return "8/8 PASS", nil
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
