package githubcontract

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRepositoryGitHubContract(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	if err := Validate(root); err != nil {
		t.Fatal(err)
	}
}

func TestRejectsMutableActionReference(t *testing.T) {
	root := t.TempDir()
	if err := os.MkdirAll(filepath.Join(root, ".github", "workflows"), 0o755); err != nil {
		t.Fatal(err)
	}
	body := "on: workflow_dispatch\npermissions:\n  contents: read\njobs:\n  x:\n    steps:\n      - uses: actions/checkout@v4\n"
	for _, name := range []string{"ci.yml", "codeql.yml", "reproducible-build.yml"} {
		if err := os.WriteFile(filepath.Join(root, ".github", "workflows", name), []byte(body), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(root, ".github", "dependabot.yml"), []byte("version: 2\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := Validate(root); err == nil {
		t.Fatal("expected mutable action reference to be rejected")
	}
}

func copyGitHubFixture(t *testing.T) string {
	t.Helper()
	src := filepath.Clean(filepath.Join("..", "..", ".github"))
	root := t.TempDir()
	if err := os.MkdirAll(filepath.Join(root, ".github", "workflows"), 0o755); err != nil {
		t.Fatal(err)
	}
	for _, rel := range []string{"workflows/ci.yml", "workflows/codeql.yml", "workflows/reproducible-build.yml", "dependabot.yml"} {
		b, err := os.ReadFile(filepath.Join(src, filepath.FromSlash(rel)))
		if err != nil {
			t.Fatal(err)
		}
		dst := filepath.Join(root, ".github", filepath.FromSlash(rel))
		if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(dst, b, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	return root
}

func TestRejectsDevelopmentPushCoverageDrift(t *testing.T) {
	root := copyGitHubFixture(t)
	p := filepath.Join(root, ".github", "workflows", "ci.yml")
	b, err := os.ReadFile(p)
	if err != nil {
		t.Fatal(err)
	}
	bad := strings.Replace(string(b), `branches: ["main", "develop", "develop/**", "release/**", "routing/**", "validation/**"]`, `branches: ["main", "develop", "release/**", "routing/**", "validation/**"]`, 1)
	if err := os.WriteFile(p, []byte(bad), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := Validate(root); err == nil {
		t.Fatal("expected develop/** push coverage drift rejection")
	}
}

func TestRejectsMissingWindowsPowerShellContractExecution(t *testing.T) {
	root := copyGitHubFixture(t)
	p := filepath.Join(root, ".github", "workflows", "ci.yml")
	b, err := os.ReadFile(p)
	if err != nil {
		t.Fatal(err)
	}
	bad := strings.ReplaceAll(string(b), "Test-PowerShell-Compatibility-DEV5.ps1", "Test-PowerShell-Compatibility-DEV5.REMOVED")
	if err := os.WriteFile(p, []byte(bad), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := Validate(root); err == nil {
		t.Fatal("expected missing Windows PowerShell compatibility execution rejection")
	}
}

func TestRejectsCommentOnlyTriggerClaims(t *testing.T) {
	root := copyGitHubFixture(t)
	p := filepath.Join(root, ".github", "workflows", "ci.yml")
	b, err := os.ReadFile(p)
	if err != nil {
		t.Fatal(err)
	}
	bad := strings.Replace(string(b), "  push:\n", "  # push:\n", 1)
	if err := os.WriteFile(p, []byte(bad), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := Validate(root); err == nil {
		t.Fatal("expected comment-only push trigger to be rejected")
	}
}

func TestRejectsLogOnlyPowerShellContractClaim(t *testing.T) {
	root := copyGitHubFixture(t)
	p := filepath.Join(root, ".github", "workflows", "ci.yml")
	b, err := os.ReadFile(p)
	if err != nil {
		t.Fatal(err)
	}
	bad := strings.Replace(string(b), `run: '& .\scripts\Test-PowerShell-Compatibility-DEV5.ps1'`, `run: Write-Host 'scripts/Test-PowerShell-Compatibility-DEV5.ps1'`, 1)
	if err := os.WriteFile(p, []byte(bad), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := Validate(root); err == nil {
		t.Fatal("expected log-only compatibility claim to be rejected")
	}
}
