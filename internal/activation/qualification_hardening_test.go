package activation

import (
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
	"testing"

	"skyrimmodops/supervisor/internal/buildinfo"
)

func writeActivationOwnerForTest(t *testing.T, root, txid, kind string) {
	t.Helper()
	b, err := json.Marshal(map[string]any{
		"schema_version": "modops.v450-activation-owner.v1",
		"version":        buildinfo.Version,
		"transaction_id": txid,
		"artifact_kind":  kind,
	})
	if err != nil {
		t.Fatal(err)
	}
	b = append(b, '\n')
	if err := os.WriteFile(filepath.Join(root, ".modops-activation-owner.json"), b, 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestRemoveOwnedRootRequiresExactOwner(t *testing.T) {
	root := filepath.Join(t.TempDir(), "owned")
	if err := os.Mkdir(root, 0o700); err != nil {
		t.Fatal(err)
	}
	writeActivationOwnerForTest(t, root, "aaaaaaaaaaaa", "QUALIFICATION_MOD")
	if err := os.WriteFile(filepath.Join(root, "payload.txt"), []byte("ok"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := removeOwnedRoot(root, "bbbbbbbbbbbb", "QUALIFICATION_MOD"); err == nil {
		t.Fatal("expected owner transaction mismatch rejection")
	}
	if _, err := os.Stat(root); err != nil {
		t.Fatalf("mismatched rollback removed root: %v", err)
	}
	if err := removeOwnedRoot(root, "aaaaaaaaaaaa", "QUALIFICATION_MOD"); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(root); !os.IsNotExist(err) {
		t.Fatalf("owned root not removed: %v", err)
	}
}

func TestRemoveOwnedRootDoesNotRecursivelyDeleteUnownedTree(t *testing.T) {
	root := filepath.Join(t.TempDir(), "unowned")
	if err := os.Mkdir(root, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "payload.txt"), []byte("keep"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := removeOwnedRoot(root, "aaaaaaaaaaaa", "QUALIFICATION_MOD"); err == nil {
		t.Fatal("expected non-empty unowned root rejection")
	}
	if _, err := os.Stat(filepath.Join(root, "payload.txt")); err != nil {
		t.Fatalf("unowned payload removed: %v", err)
	}
}

func TestRemoveOwnedRootRejectsSymlinkedContent(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("symlink creation may require privilege; Windows reparse rejection is covered by filex")
	}
	base := t.TempDir()
	outside := filepath.Join(base, "outside.txt")
	if err := os.WriteFile(outside, []byte("outside"), 0o600); err != nil {
		t.Fatal(err)
	}
	root := filepath.Join(base, "owned")
	if err := os.Mkdir(root, 0o700); err != nil {
		t.Fatal(err)
	}
	writeActivationOwnerForTest(t, root, "aaaaaaaaaaaa", "QUALIFICATION_MOD")
	if err := os.Symlink(outside, filepath.Join(root, "link.txt")); err != nil {
		t.Fatal(err)
	}
	if err := removeOwnedRoot(root, "aaaaaaaaaaaa", "QUALIFICATION_MOD"); err == nil {
		t.Fatal("expected symlink tree rejection")
	}
	if _, err := os.Stat(outside); err != nil {
		t.Fatalf("outside target changed: %v", err)
	}
}
