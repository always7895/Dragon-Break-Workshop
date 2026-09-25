package outputx

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

const partialOwnerData = "synthetic pre-existing partial\n"

func newPartialTransaction(t *testing.T, final string) *Transaction {
	t.Helper()
	tx, err := Begin(final, "PARTIAL_OWNERSHIP_TEST")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(tx.Abort)
	if err := os.WriteFile(filepath.Join(tx.WorkDir, "safe.txt"), []byte("synthetic transaction payload\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	return tx
}

func createPartialConflict(t *testing.T, path, kind string) os.FileInfo {
	t.Helper()
	switch kind {
	case "empty_file", "file":
		data := ""
		if kind == "file" {
			data = partialOwnerData
		}
		if err := os.WriteFile(path, []byte(data), 0o600); err != nil {
			t.Fatal(err)
		}
	case "empty_directory", "nonempty_directory":
		if err := os.Mkdir(path, 0o700); err != nil {
			t.Fatal(err)
		}
		if kind == "nonempty_directory" {
			if err := os.WriteFile(filepath.Join(path, "owner.txt"), []byte(partialOwnerData), 0o600); err != nil {
				t.Fatal(err)
			}
		}
	default:
		t.Fatalf("unknown isolated fixture kind: %s", kind)
	}
	info, err := os.Lstat(path)
	if err != nil {
		t.Fatal(err)
	}
	return info
}

func assertPartialPreserved(t *testing.T, path, kind string, before os.FileInfo) {
	t.Helper()
	after, err := os.Lstat(path)
	if err != nil {
		t.Fatalf("pre-existing partial disappeared: %v", err)
	}
	if before.Mode() != after.Mode() || before.Size() != after.Size() || !before.ModTime().Equal(after.ModTime()) {
		t.Fatal("pre-existing partial metadata changed")
	}
	if after.IsDir() {
		entries, err := os.ReadDir(path)
		if err != nil {
			t.Fatal(err)
		}
		if kind == "empty_directory" {
			if len(entries) != 0 {
				t.Fatal("pre-existing empty partial directory was populated")
			}
			return
		}
		if len(entries) != 1 || entries[0].Name() != "owner.txt" {
			t.Fatal("pre-existing partial directory contents changed")
		}
		path = filepath.Join(path, "owner.txt")
	}
	data, err := os.ReadFile(path)
	want := partialOwnerData
	if kind == "empty_file" {
		want = ""
	}
	if err != nil || string(data) != want {
		t.Fatalf("pre-existing partial bytes changed: data=%q err=%v", data, err)
	}
}

func assertPartialConflictRejected(t *testing.T, tx *Transaction, partial string, got Published, err error) {
	t.Helper()
	var pathErr *os.PathError
	if !errors.As(err, &pathErr) || pathErr.Op != "open" || pathErr.Path != partial {
		t.Fatalf("expected exclusive-create rejection for the partial path: %v", err)
	}
	if !reflect.DeepEqual(got, Published{}) || !tx.closed {
		t.Fatal("failed transaction returned publication state or stayed open")
	}
	for _, path := range []string{tx.WorkDir, tx.FinalDir, tx.FinalDir + ".zip"} {
		if _, err := os.Lstat(path); !os.IsNotExist(err) {
			t.Fatalf("failed transaction left its staging/final output: %s: %v", path, err)
		}
	}
}

func TestCommitPreservesPreexistingPartial(t *testing.T) {
	for _, kind := range []string{"empty_file", "file", "empty_directory"} {
		for _, beforeBegin := range []bool{false, true} {
			t.Run(fmt.Sprintf("%s_before_begin_%t", kind, beforeBegin), func(t *testing.T) {
				final := filepath.Join(t.TempDir(), "artifact")
				partial := final + ".zip.partial"
				var before os.FileInfo
				if beforeBegin {
					before = createPartialConflict(t, partial, kind)
				}
				tx := newPartialTransaction(t, final)
				if !beforeBegin {
					before = createPartialConflict(t, partial, kind)
				}
				got, err := tx.Commit()
				if err == nil {
					_, statErr := os.Lstat(partial)
					t.Fatalf("pre-existing partial was replaced by artifact transaction: audit_passed=%t partial_missing=%t", got.Audit.Passed, os.IsNotExist(statErr))
				}
				assertPartialConflictRejected(t, tx, partial, got, err)
				assertPartialPreserved(t, partial, kind, before)
			})
		}
	}
}

func TestCommitPartialOwnershipControls(t *testing.T) {
	for _, name := range []string{"no_conflict", "unrelated_partial", "nonempty_directory"} {
		t.Run(name, func(t *testing.T) {
			final := filepath.Join(t.TempDir(), "artifact")
			tx := newPartialTransaction(t, final)
			partial := final + ".zip.partial"
			var before os.FileInfo
			unrelated := filepath.Join(filepath.Dir(final), "unrelated.zip.partial")
			if name == "unrelated_partial" {
				before = createPartialConflict(t, unrelated, "file")
			} else if name == "nonempty_directory" {
				before = createPartialConflict(t, partial, name)
			}
			got, err := tx.Commit()
			if name == "nonempty_directory" {
				assertPartialConflictRejected(t, tx, partial, got, err)
				assertPartialPreserved(t, partial, name, before)
				return
			}
			if err != nil || !got.Audit.Passed || got.Audit.FilesVerified != 1 || got.Directory != final || got.ZIP != final+".zip" || !tx.closed {
				t.Fatalf("isolated successful transaction control changed: %+v err=%v", got, err)
			}
			if err := VerifyExtracted(got.Directory); err != nil {
				t.Fatal(err)
			}
			for _, path := range []string{partial, tx.WorkDir} {
				if _, err := os.Lstat(path); !os.IsNotExist(err) {
					t.Fatalf("successful transaction left staging output: %s: %v", path, err)
				}
			}
			if name == "unrelated_partial" {
				assertPartialPreserved(t, unrelated, "file", before)
			}
		})
	}
}
