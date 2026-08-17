package hashx

import (
	"os"
	"path/filepath"
	"testing"
)

func TestFileStable(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "stable.txt")
	if err := os.WriteFile(path, []byte("stable\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	got, err := FileStable(path, 2)
	if err != nil {
		t.Fatal(err)
	}
	if got.SHA256 != Bytes([]byte("stable\n")) || got.Size != int64(len("stable\n")) || !got.PathIdentityStable || got.Attempts < 1 {
		t.Fatalf("unexpected stable result: %+v", got)
	}
}

func TestFileStableRejectsNonRegular(t *testing.T) {
	_, err := FileStable(t.TempDir(), 1)
	if err == nil {
		t.Fatal("expected non-regular file rejection")
	}
}
