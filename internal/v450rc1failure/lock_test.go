package v450rc1failure

import (
	"archive/zip"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"

	"skyrimmodops/supervisor/internal/hashx"
)

func TestVerifyAcceptsExactRegressionEvidence(t *testing.T) {
	root := t.TempDir()
	if err := os.MkdirAll(filepath.Join(root, "config"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(root, "fixtures", "v450-rc1-failure"), 0o755); err != nil {
		t.Fatal(err)
	}
	evidenceRel := "fixtures/v450-rc1-failure/evidence.zip"
	evidencePath := filepath.Join(root, filepath.FromSlash(evidenceRel))
	f, err := os.Create(evidencePath)
	if err != nil {
		t.Fatal(err)
	}
	zw := zip.NewWriter(f)
	members := map[string]string{
		"diagnosis.txt":                     "Supervisor policy identity/boundary mismatch.",
		"download-verify.txt":               "PASS",
		"install-output.txt":                "Supervisor policy identity/boundary mismatch.\nV450_RC1_INSTALLER=FAIL\n",
		"provider-adapters.json":            `{}`,
		"supervisor-policy.json":            `{"version":"0.2.0-preview.4.5.0.rc.1"}`,
		"Test-PowerShell-Compatibility.ps1": `$policy.version -ne '0.2.0-preview.4.4.0.rc.7'`,
	}
	for name, body := range members {
		w, e := zw.Create(name)
		if e != nil {
			t.Fatal(e)
		}
		if _, e = w.Write([]byte(body)); e != nil {
			t.Fatal(e)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	if err := f.Close(); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(evidencePath)
	if err != nil {
		t.Fatal(err)
	}
	h, err := hashx.FileStable(evidencePath, 3)
	if err != nil {
		t.Fatal(err)
	}
	lock := Lock{SchemaVersion: "modops.v450-rc1-installer-failure-regression-lock.v1", FailedCandidate: "0.2.0-preview.4.5.0.rc.1", Classification: "POWERSHELL_POLICY_VERSION_PIN_DRIFT", Evidence: artifactLock{Filename: "evidence.zip", RelativePath: evidenceRel, SizeBytes: info.Size(), SHA256: h.SHA256}, ExpectedSupervisorPolicyVersion: "0.2.0-preview.4.5.0.rc.1", StalePowerShellPolicyPin: "0.2.0-preview.4.4.0.rc.7", ExpectedInstallerMarker: "V450_RC1_INSTALLER=FAIL", ExpectedError: "Supervisor policy identity/boundary mismatch.", RC1RerunProhibited: true}
	b, _ := json.Marshal(lock)
	if err := os.WriteFile(filepath.Join(root, "config", "v450-rc1-installer-failure-lock.json"), b, 0o644); err != nil {
		t.Fatal(err)
	}
	r, err := Verify(root)
	if err != nil {
		t.Fatal(err)
	}
	if !r.Passed || !r.InstallerFailedClosed || !r.ActivationPreflightNotExecuted {
		t.Fatalf("unexpected result: %+v", r)
	}
}
