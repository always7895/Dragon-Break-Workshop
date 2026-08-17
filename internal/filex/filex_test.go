package filex

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestRequireRegular(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "a.txt")
	if err := os.WriteFile(path, []byte("ok"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, _, err := RequireRegular(path); err != nil {
		t.Fatal(err)
	}
	if _, _, err := RequireRegular(dir); err == nil {
		t.Fatal("expected directory rejection")
	}
}

func TestRequireRegularRejectsSymlinkAncestor(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("creating symlinks may require Windows developer mode")
	}
	root := t.TempDir()
	realDir := filepath.Join(root, "real")
	if err := os.Mkdir(realDir, 0o700); err != nil {
		t.Fatal(err)
	}
	file := filepath.Join(realDir, "a.txt")
	if err := os.WriteFile(file, []byte("ok"), 0o600); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(root, "link")
	if err := os.Symlink(realDir, link); err != nil {
		t.Fatal(err)
	}
	if _, _, err := RequireRegular(filepath.Join(link, "a.txt")); err == nil {
		t.Fatal("expected symlink ancestor rejection")
	}
}
