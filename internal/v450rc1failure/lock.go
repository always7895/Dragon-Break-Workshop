package v450rc1failure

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

const maxEvidenceFileBytes = 2 * 1024 * 1024

type artifactLock struct {
	Filename     string `json:"filename"`
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
}

type Lock struct {
	SchemaVersion                   string       `json:"schema_version"`
	FailedCandidate                 string       `json:"failed_candidate"`
	Classification                  string       `json:"classification"`
	Evidence                        artifactLock `json:"evidence"`
	ExpectedSupervisorPolicyVersion string       `json:"expected_supervisor_policy_version"`
	StalePowerShellPolicyPin        string       `json:"stale_powershell_policy_pin"`
	ExpectedInstallerMarker         string       `json:"expected_installer_marker"`
	ExpectedError                   string       `json:"expected_error"`
	ActivationPreflightExecuted     bool         `json:"activation_preflight_executed"`
	RealMO2WriteAttempted           bool         `json:"real_mo2_write_attempted"`
	FormalProfileWriteAttempted     bool         `json:"formal_profile_write_attempted"`
	ModActivationAttempted          bool         `json:"mod_activation_attempted"`
	RC1RerunProhibited              bool         `json:"rc1_rerun_prohibited"`
}

type Result struct {
	Passed                         bool   `json:"passed"`
	Classification                 string `json:"classification"`
	EvidenceSHA256                 string `json:"evidence_sha256"`
	EvidenceSizeBytes              int64  `json:"evidence_size_bytes"`
	SupervisorPolicyVersion        string `json:"supervisor_policy_version"`
	StalePowerShellPolicyPin       string `json:"stale_powershell_policy_pin"`
	InstallerFailedClosed          bool   `json:"installer_failed_closed"`
	ActivationPreflightNotExecuted bool   `json:"activation_preflight_not_executed"`
	RC1RerunProhibited             bool   `json:"rc1_rerun_prohibited"`
}

type policyIdentity struct {
	Version string `json:"version"`
}

func Verify(root string) (Result, error) {
	var lock Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc1-installer-failure-lock.json"), 1024*1024, &lock, true); err != nil {
		return Result{}, err
	}
	if lock.SchemaVersion != "modops.v450-rc1-installer-failure-regression-lock.v1" || lock.FailedCandidate != "0.2.0-preview.4.5.0.rc.1" || lock.Classification != "POWERSHELL_POLICY_VERSION_PIN_DRIFT" {
		return Result{}, errors.New("v4.5.0 RC1 installer failure lock identity mismatch")
	}
	if !lock.RC1RerunProhibited || lock.ActivationPreflightExecuted || lock.RealMO2WriteAttempted || lock.FormalProfileWriteAttempted || lock.ModActivationAttempted {
		return Result{}, errors.New("v4.5.0 RC1 failure safety boundary mismatch")
	}
	if filepath.Base(lock.Evidence.RelativePath) != lock.Evidence.Filename || filepath.IsAbs(lock.Evidence.RelativePath) || strings.Contains(filepath.Clean(lock.Evidence.RelativePath), ".."+string(filepath.Separator)) {
		return Result{}, errors.New("v4.5.0 RC1 evidence path is not package-local")
	}
	evidencePath := filepath.Join(root, filepath.FromSlash(lock.Evidence.RelativePath))
	info, err := os.Stat(evidencePath)
	if err != nil {
		return Result{}, err
	}
	if !info.Mode().IsRegular() || info.Size() != lock.Evidence.SizeBytes {
		return Result{}, errors.New("v4.5.0 RC1 evidence size/type mismatch")
	}
	h, err := hashx.FileStable(evidencePath, 3)
	if err != nil {
		return Result{}, err
	}
	if !strings.EqualFold(h.SHA256, lock.Evidence.SHA256) {
		return Result{}, errors.New("v4.5.0 RC1 evidence SHA-256 mismatch")
	}
	zr, err := zip.OpenReader(evidencePath)
	if err != nil {
		return Result{}, err
	}
	defer zr.Close()
	required := map[string]bool{
		"diagnosis.txt":                     false,
		"download-verify.txt":               false,
		"install-output.txt":                false,
		"provider-adapters.json":            false,
		"supervisor-policy.json":            false,
		"Test-PowerShell-Compatibility.ps1": false,
	}
	content := map[string][]byte{}
	for _, f := range zr.File {
		if _, ok := required[f.Name]; !ok {
			return Result{}, fmt.Errorf("unexpected RC1 failure evidence member: %s", f.Name)
		}
		if f.UncompressedSize64 > maxEvidenceFileBytes {
			return Result{}, fmt.Errorf("oversized RC1 failure evidence member: %s", f.Name)
		}
		rc, err := f.Open()
		if err != nil {
			return Result{}, err
		}
		b, err := io.ReadAll(io.LimitReader(rc, maxEvidenceFileBytes+1))
		rc.Close()
		if err != nil {
			return Result{}, err
		}
		if len(b) > maxEvidenceFileBytes {
			return Result{}, fmt.Errorf("oversized RC1 failure evidence member after read: %s", f.Name)
		}
		required[f.Name] = true
		content[f.Name] = b
	}
	for name, ok := range required {
		if !ok {
			return Result{}, fmt.Errorf("missing RC1 failure evidence member: %s", name)
		}
	}
	var policy policyIdentity
	if err := json.Unmarshal(content["supervisor-policy.json"], &policy); err != nil {
		return Result{}, err
	}
	if policy.Version != lock.ExpectedSupervisorPolicyVersion {
		return Result{}, errors.New("RC1 evidence supervisor-policy version mismatch")
	}
	ps := string(content["Test-PowerShell-Compatibility.ps1"])
	if !strings.Contains(ps, "$policy.version -ne '"+lock.StalePowerShellPolicyPin+"'") {
		return Result{}, errors.New("RC1 evidence stale PowerShell version pin not reproduced")
	}
	out := string(content["install-output.txt"])
	diagnosis := string(content["diagnosis.txt"])
	if !strings.Contains(out, lock.ExpectedInstallerMarker) || !strings.Contains(out, lock.ExpectedError) || !strings.Contains(diagnosis, lock.ExpectedError) {
		return Result{}, errors.New("RC1 evidence does not prove the accepted fail-closed classification")
	}
	if strings.Contains(out, "MODOPS_V450_RC1_ACTIVATION_TARGET_PREFLIGHT=PASS") || strings.Contains(out, "REAL_MO2_WRITE_ATTEMPTED=true") {
		return Result{}, errors.New("RC1 evidence unexpectedly indicates target write/preflight execution")
	}
	return Result{
		Passed: true, Classification: lock.Classification, EvidenceSHA256: strings.ToUpper(h.SHA256), EvidenceSizeBytes: info.Size(),
		SupervisorPolicyVersion: policy.Version, StalePowerShellPolicyPin: lock.StalePowerShellPolicyPin,
		InstallerFailedClosed: true, ActivationPreflightNotExecuted: true, RC1RerunProhibited: true,
	}, nil
}
