package modarchive

import (
	"os"
	"path/filepath"
	"testing"
)

func TestSnapshotTopLevelDeterministic(t *testing.T) {
	root := t.TempDir()
	if err := os.Mkdir(filepath.Join(root, "B"), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(root, "a"), 0o700); err != nil {
		t.Fatal(err)
	}
	a, err := snapshotTopLevel(root)
	if err != nil {
		t.Fatal(err)
	}
	b, err := snapshotTopLevel(root)
	if err != nil {
		t.Fatal(err)
	}
	if a.Digest == "" || a.Digest != b.Digest || len(a.Entries) != 2 {
		t.Fatalf("bad inventory: %+v %+v", a, b)
	}
}

func TestPathWithin(t *testing.T) {
	root := filepath.Join(t.TempDir(), "profiles")
	child := filepath.Join(root, "Formal")
	if !pathWithin(root, child) {
		t.Fatal("expected child")
	}
	if pathWithin(root, filepath.Join(filepath.Dir(root), "escape")) {
		t.Fatal("unexpected escape")
	}
}
