package supervisor

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestProtectedSnapshotDetectsMetadataOnlyChange(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "protected.txt")
	if err := os.WriteFile(path, []byte("same bytes"), 0o600); err != nil {
		t.Fatal(err)
	}
	target := ResolvedProtected{ProtectedTarget: ProtectedTarget{ID: "p", Kind: "FILE", Required: true, MaxFiles: 1, MaxBytes: 1024}, ResolvedPath: path}
	before := CaptureSnapshots([]ResolvedProtected{target})
	future := time.Now().Add(3 * time.Second)
	if err := os.Chtimes(path, future, future); err != nil {
		t.Fatal(err)
	}
	after := CaptureSnapshots([]ResolvedProtected{target})
	ok, problems := CompareSnapshots(before, after)
	if ok {
		t.Fatal("metadata-only change was not detected")
	}
	if !strings.Contains(strings.Join(problems, "\n"), "metadata changed") {
		t.Fatalf("unexpected problems: %v", problems)
	}
}

func TestProtectedTreeMetadataFingerprintIncludesDirectories(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "tree")
	if err := os.MkdirAll(filepath.Join(dir, "nested"), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "nested", "a.txt"), []byte("same"), 0o600); err != nil {
		t.Fatal(err)
	}
	target := ResolvedProtected{ProtectedTarget: ProtectedTarget{ID: "tree", Kind: "TREE", Required: true, MaxFiles: 10, MaxBytes: 1024}, ResolvedPath: dir}
	before := CaptureSnapshots([]ResolvedProtected{target})
	future := time.Now().Add(3 * time.Second)
	if err := os.Chtimes(filepath.Join(dir, "nested"), future, future); err != nil {
		t.Fatal(err)
	}
	after := CaptureSnapshots([]ResolvedProtected{target})
	ok, problems := CompareSnapshots(before, after)
	if ok {
		t.Fatal("directory metadata-only change was not detected")
	}
	if !strings.Contains(strings.Join(problems, "\n"), "metadata changed") {
		t.Fatalf("unexpected problems: %v", problems)
	}
}
