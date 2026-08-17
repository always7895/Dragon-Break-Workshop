package githubcontract

import (
	"os"
	"path/filepath"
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
