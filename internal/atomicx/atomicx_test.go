package atomicx

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func TestAppendLineRejectsSymlinkTarget(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("creating symlinks may require Windows developer mode")
	}
	root := t.TempDir()
	target := filepath.Join(root, "target.txt")
	if err := os.WriteFile(target, []byte("original\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(root, "journal.jsonl")
	if err := os.Symlink(target, link); err != nil {
		t.Fatal(err)
	}
	if err := AppendLine(link, []byte("tamper")); err == nil {
		t.Fatal("expected symlink append rejection")
	}
	data, err := os.ReadFile(target)
	if err != nil {
		t.Fatal(err)
	}
	if string(data) != "original\n" {
		t.Fatalf("target changed: %q", data)
	}
}

func TestReplacePrepared(t *testing.T) {
	d := t.TempDir()
	dst := filepath.Join(d, "target.txt")
	src := filepath.Join(d, "prepared.tmp")
	if err := os.WriteFile(dst, []byte("before"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(src, []byte("after"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := ReplacePrepared(src, dst); err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(dst)
	if err != nil {
		t.Fatal(err)
	}
	if string(b) != "after" {
		t.Fatalf("got %q", b)
	}
	if _, err := os.Stat(src); !os.IsNotExist(err) {
		t.Fatalf("prepared path still exists: %v", err)
	}
}
