package main

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"

	"skyrimmodops/supervisor/internal/hashx"
)

func v450RC11PackageRoot(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	return filepath.Clean(filepath.Join(filepath.Dir(file), "..", ".."))
}

func TestV450RC11CommitPathQualificationCannotBeRerunFromRC12(t *testing.T) {
	root := v450RC11PackageRoot(t)
	protected := []string{
		filepath.Join(root, "config", "v450-rc10-windows-acceptance-lock.json"),
		filepath.Join(root, "fixtures", "v450-rc10-acceptance", "ModOps-v450-RC10-Windows-Acceptance-Event61.zip"),
	}
	before := make(map[string]string, len(protected))
	for _, p := range protected {
		h, err := hashx.File(p)
		if err != nil {
			t.Fatal(err)
		}
		before[p] = h
	}

	out := t.TempDir()
	err := cmdV450FormalProfileActivationCommitPathQualify([]string{"--package-root", root, "--out", out})
	if err == nil {
		t.Fatal("RC12 must not rerun the RC11.1 qualification command")
	}
	if _, statErr := os.Stat(filepath.Join(out, "formal-profile-activation-commit-path-qualification.json")); !os.IsNotExist(statErr) {
		t.Fatalf("RC12 rerun guard unexpectedly emitted qualification artifact: %v", statErr)
	}
	for _, p := range protected {
		after, err := hashx.File(p)
		if err != nil {
			t.Fatal(err)
		}
		if after != before[p] {
			t.Fatalf("version guard mutated protected evidence: %s", p)
		}
	}
}
