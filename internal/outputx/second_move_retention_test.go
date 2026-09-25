package outputx

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

// The first move is real, while the second returns a deterministic error.
// Replacement paths model lost ownership; these are isolated filesystem
// fixtures, not qualification of concurrent use or a no-replace primitive.
func TestCommitSecondMoveFailureRetainsPaths(t *testing.T) {
	for _, mode := range []string{"original_outputs", "replaced_final_directory", "replaced_partial_and_redirected_handle"} {
		t.Run(mode, func(t *testing.T) {
			root := t.TempDir()
			final := filepath.Join(root, "artifact")
			tx, err := Begin(final, "second-move-retention-test")
			if err != nil {
				t.Fatal(err)
			}
			defer tx.Abort()
			payload := []byte("owned artifact payload\n")
			if err := os.WriteFile(filepath.Join(tx.WorkDir, "payload.txt"), payload, 0o600); err != nil {
				t.Fatal(err)
			}
			foreignDir := filepath.Join(root, "foreign-workdir")
			if err := os.Mkdir(foreignDir, 0o700); err != nil {
				t.Fatal(err)
			}
			foreignFile := filepath.Join(foreignDir, "keep.txt")
			foreign := []byte("unrelated fixture bytes\n")
			if err := os.WriteFile(foreignFile, foreign, 0o600); err != nil {
				t.Fatal(err)
			}
			partial := final + ".zip.partial"
			retainedDir, retainedZIP := final, partial
			var replacement string
			var calls int
			moveErr := &os.LinkError{Op: "rename", Old: partial, New: final + ".zip", Err: os.ErrPermission}
			published, err := tx.commitWithRename(func(from, to string) error {
				calls++
				if calls == 1 {
					return os.Rename(from, to)
				}
				if calls != 2 || from != partial || to != final+".zip" {
					t.Fatalf("unexpected rename #%d: %q -> %q", calls, from, to)
				}
				switch mode {
				case "replaced_final_directory":
					retainedDir = filepath.Join(root, "original-directory")
					if err := os.Rename(final, retainedDir); err != nil {
						t.Fatal(err)
					}
					if err := os.Mkdir(final, 0o700); err != nil {
						t.Fatal(err)
					}
					replacement = filepath.Join(final, "keep.txt")
					if err := os.WriteFile(replacement, foreign, 0o600); err != nil {
						t.Fatal(err)
					}
				case "replaced_partial_and_redirected_handle":
					retainedZIP = filepath.Join(root, "original.zip")
					if err := os.Rename(partial, retainedZIP); err != nil {
						t.Fatal(err)
					}
					replacement = partial
					if err := os.WriteFile(replacement, foreign, 0o600); err != nil {
						t.Fatal(err)
					}
					tx.WorkDir = foreignDir
				}
				return moveErr
			})
			if calls != 2 || !errors.Is(err, moveErr) || !reflect.DeepEqual(published, Published{}) {
				t.Fatalf("failure result changed: calls=%d, published=%+v, err=%v", calls, published, err)
			}
			var failure TransactionFailure
			if !errors.As(err, &failure) {
				t.Fatalf("structured failure missing: %v", err)
			}
			snapshot := failure.Snapshot()
			if snapshot.Phase != "MOVE_ZIP" || snapshot.Publication != "DIRECTORY_TRANSITION_RECORDED" || snapshot.Cleanup != "RETAINED" {
				t.Fatalf("second-move failure must retain paths: %+v", snapshot)
			}
			// Existing deferred Abort callers must not start another cleanup.
			tx.Abort()
			if again, err := tx.Commit(); err == nil || !reflect.DeepEqual(again, Published{}) {
				t.Fatalf("closed handle attempted successful republication: %+v, %v", again, err)
			}
			if err := VerifyExtracted(retainedDir); err != nil {
				t.Fatalf("original directory was not retained: %v", err)
			}
			if audit, err := AuditZIP(retainedZIP, DefaultMaxBytes); err != nil || !audit.Passed {
				t.Fatalf("original ZIP was not retained: %+v, %v", audit, err)
			}
			for _, path := range []string{foreignFile, replacement} {
				if path == "" {
					continue
				}
				got, err := os.ReadFile(path)
				if err != nil || string(got) != string(foreign) {
					t.Fatalf("unowned fixture changed at %q: %q, %v", path, got, err)
				}
			}
		})
	}
}

func TestCommitFirstMoveFailurePreservesPrimaryError(t *testing.T) {
	tx, err := Begin(filepath.Join(t.TempDir(), "artifact"), "first-move-control")
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Abort()
	if err := os.WriteFile(filepath.Join(tx.WorkDir, "payload.txt"), []byte("payload"), 0o600); err != nil {
		t.Fatal(err)
	}
	primary := errors.New("injected first move error")
	calls := 0
	published, err := tx.commitWithRename(func(string, string) error { calls++; return primary })
	var failure TransactionFailure
	if calls != 1 || !errors.Is(err, primary) || !errors.As(err, &failure) || !reflect.DeepEqual(published, Published{}) {
		t.Fatalf("first-move error changed: calls=%d, published=%+v, err=%v", calls, published, err)
	}
	if failure.Snapshot().Phase != "MOVE_DIRECTORY" {
		t.Fatalf("first-move phase changed: %+v", failure.Snapshot())
	}
}
