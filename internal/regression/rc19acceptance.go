package regression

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

type rc19AcceptanceLock struct {
	SchemaVersion string `json:"schema_version"`
	Discovery     struct {
		Filename      string `json:"filename"`
		Size          int64  `json:"size"`
		SHA256        string `json:"sha256"`
		ManifestFiles int    `json:"artifact_manifest_files"`
	} `json:"discovery_artifact"`
	AcceptanceDecision struct {
		Filename string `json:"filename"`
		Size     int64  `json:"size"`
		SHA256   string `json:"sha256"`
	} `json:"acceptance_decision_artifact"`
	SelfValidation struct {
		Filename string `json:"filename"`
		Size     int64  `json:"size"`
		SHA256   string `json:"sha256"`
		Bundled  bool   `json:"bundled"`
		Status   string `json:"status"`
	} `json:"self_validation_artifact"`
	FormalReleaseDeferredTo string `json:"formal_release_deferred_to"`
	FormalReleaseAllowed    bool   `json:"formal_release_allowed"`
}

func VerifyRC19WindowsAcceptance(root string) error {
	lockPath := filepath.Join(root, "fixtures", "rc19", "windows-acceptance-lock.json")
	data, err := jsonx.ReadFileBytes(lockPath, 1<<20)
	if err != nil {
		return err
	}
	var lock rc19AcceptanceLock
	if err := jsonx.DecodeOneUnique(data, &lock, true, true); err != nil {
		return err
	}
	if lock.SchemaVersion != "modops.rc19-windows-acceptance-lock.v1" || lock.FormalReleaseAllowed || lock.FormalReleaseDeferredTo != "0.2.0-preview.4.3.0.rc.20" {
		return errors.New("RC19 acceptance lock identity mismatch")
	}
	artifact := filepath.Join(root, "fixtures", "rc19", lock.Discovery.Filename)
	info, err := os.Stat(artifact)
	if err != nil {
		return err
	}
	if info.Size() != lock.Discovery.Size {
		return errors.New("RC19 discovery artifact size mismatch")
	}
	h, err := hashx.File(artifact)
	if err != nil {
		return err
	}
	if !strings.EqualFold(h, lock.Discovery.SHA256) {
		return errors.New("RC19 discovery artifact SHA-256 mismatch")
	}
	zr, err := zip.OpenReader(artifact)
	if err != nil {
		return err
	}
	defer zr.Close()
	entries := map[string]*zip.File{}
	for _, f := range zr.File {
		if _, exists := entries[f.Name]; exists {
			return fmt.Errorf("duplicate RC19 ZIP entry: %s", f.Name)
		}
		entries[f.Name] = f
		rc, err := f.Open()
		if err != nil {
			return err
		}
		_, err = io.Copy(io.Discard, rc)
		closeErr := rc.Close()
		if err != nil {
			return err
		}
		if closeErr != nil {
			return closeErr
		}
	}
	mf, ok := entries["ARTIFACT-MANIFEST.json"]
	if !ok {
		return errors.New("RC19 discovery artifact manifest missing")
	}
	rc, _ := mf.Open()
	manifestData, err := io.ReadAll(rc)
	_ = rc.Close()
	if err != nil {
		return err
	}
	var manifest struct {
		Files []struct {
			Path   string `json:"path"`
			Size   int64  `json:"size"`
			SHA256 string `json:"sha256"`
		} `json:"files"`
	}
	if err := json.Unmarshal(manifestData, &manifest); err != nil {
		return err
	}
	if len(manifest.Files) != lock.Discovery.ManifestFiles {
		return errors.New("RC19 discovery manifest count mismatch")
	}
	for _, e := range manifest.Files {
		f := entries[e.Path]
		if f == nil {
			return fmt.Errorf("RC19 discovery entry missing: %s", e.Path)
		}
		rc, _ := f.Open()
		b, err := io.ReadAll(rc)
		_ = rc.Close()
		if err != nil {
			return err
		}
		if int64(len(b)) != e.Size || !strings.EqualFold(hashx.Bytes(b), e.SHA256) {
			return fmt.Errorf("RC19 discovery manifest mismatch: %s", e.Path)
		}
	}
	decisionPath := filepath.Join(root, "fixtures", "rc19", lock.AcceptanceDecision.Filename)
	decisionInfo, err := os.Stat(decisionPath)
	if err != nil {
		return err
	}
	if decisionInfo.Size() != lock.AcceptanceDecision.Size {
		return errors.New("RC19 acceptance decision size mismatch")
	}
	decisionHash, err := hashx.File(decisionPath)
	if err != nil {
		return err
	}
	if !strings.EqualFold(decisionHash, lock.AcceptanceDecision.SHA256) {
		return errors.New("RC19 acceptance decision SHA-256 mismatch")
	}
	decisionZIP, err := zip.OpenReader(decisionPath)
	if err != nil {
		return err
	}
	defer decisionZIP.Close()
	decisionEntries := map[string]bool{}
	for _, f := range decisionZIP.File {
		if decisionEntries[f.Name] {
			return fmt.Errorf("duplicate RC19 acceptance decision ZIP entry: %s", f.Name)
		}
		decisionEntries[f.Name] = true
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
	for _, required := range []string{"RC19-Windows-Acceptance-RC20-Gates.md", "RC19-Windows-Acceptance-RC20-Gates.json", "SHA256SUMS.txt"} {
		if !decisionEntries[required] {
			return fmt.Errorf("RC19 acceptance decision entry missing: %s", required)
		}
	}
	if lock.SelfValidation.Bundled || lock.SelfValidation.Status != "PASS_BY_EXECUTOR_REPORT_PENDING_ATTACHMENT_RECHECK" {
		return errors.New("RC19 self-validation evidence status mismatch")
	}
	return nil
}
