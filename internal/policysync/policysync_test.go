package policysync

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/supervisor"
)

func writeFixture(t *testing.T, root, configSchema, configVersion, scriptSchema, scriptVersion string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Join(root, "config"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(root, "scripts"), 0o755); err != nil {
		t.Fatal(err)
	}
	policy := `{"schema_version":"` + configSchema + `","version":"` + configVersion + `"}`
	if err := os.WriteFile(filepath.Join(root, "config", "supervisor-policy.json"), []byte(policy), 0o644); err != nil {
		t.Fatal(err)
	}
	script := "if ($policy.version -ne '" + scriptVersion + "' -or $policy.schema_version -ne '" + scriptSchema + "') { throw 'mismatch' }\n"
	if err := os.WriteFile(filepath.Join(root, "scripts", "Test-PowerShell-Compatibility-DEV5.ps1"), []byte(script), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestValidateAcceptsExactParity(t *testing.T) {
	root := t.TempDir()
	writeFixture(t, root, supervisor.PolicySchema, buildinfo.Version, supervisor.PolicySchema, buildinfo.Version)
	if err := Validate(root); err != nil {
		t.Fatalf("Validate() error = %v", err)
	}
}

func TestValidateRejectsConfigSchemaDrift(t *testing.T) {
	root := t.TempDir()
	writeFixture(t, root, "modops.supervisor-policy.v3", buildinfo.Version, supervisor.PolicySchema, buildinfo.Version)
	err := Validate(root)
	if err == nil || !strings.Contains(err.Error(), "Go/config policy schema") {
		t.Fatalf("expected Go/config schema mismatch, got %v", err)
	}
}

func TestValidateRejectsPowerShellSchemaDrift(t *testing.T) {
	root := t.TempDir()
	writeFixture(t, root, supervisor.PolicySchema, buildinfo.Version, "modops.supervisor-policy.v3", buildinfo.Version)
	err := Validate(root)
	if err == nil || !strings.Contains(err.Error(), "PowerShell") {
		t.Fatalf("expected PowerShell schema mismatch, got %v", err)
	}
}

func TestValidateRejectsConfigVersionDrift(t *testing.T) {
	root := t.TempDir()
	writeFixture(t, root, supervisor.PolicySchema, "0.2.0-preview.4.4.0.rc.7", supervisor.PolicySchema, buildinfo.Version)
	err := Validate(root)
	if err == nil || !strings.Contains(err.Error(), "Go/config policy version") {
		t.Fatalf("expected Go/config version mismatch, got %v", err)
	}
}

func TestValidateRejectsPowerShellVersionDrift(t *testing.T) {
	root := t.TempDir()
	writeFixture(t, root, supervisor.PolicySchema, buildinfo.Version, supervisor.PolicySchema, "0.2.0-preview.4.4.0.rc.7")
	err := Validate(root)
	if err == nil || !strings.Contains(err.Error(), "PowerShell policy version mismatch") {
		t.Fatalf("expected PowerShell version mismatch, got %v", err)
	}
}
