package regression

import (
	"os"
	"path/filepath"
	"testing"
)

func TestVerifyRC17WindowsE2ERejectsWrongHash(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, filepath.FromSlash(RC17ArtifactRelative))
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte("not fixture"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := VerifyRC17WindowsE2E(root); err == nil {
		t.Fatal("expected fixture verification failure")
	}
}
