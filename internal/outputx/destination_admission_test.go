package outputx

import (
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

// This checks deterministic destination insertion before Commit starts, not
// insertion after its entry checks or atomic/no-clobber rename semantics.
func assertDestinationAdmission(t *testing.T, tx *Transaction, destination string, got Published, err error) {
	t.Helper()
	want := "artifact destination already exists at commit: " + destination
	if err == nil || err.Error() != want {
		t.Fatalf("missing commit-entry destination rejection: got=%v want=%q", err, want)
	}
	if !reflect.DeepEqual(got, Published{}) || !tx.closed {
		t.Fatal("rejected transaction returned publication state or stayed open")
	}
	other := tx.FinalDir
	if destination == tx.FinalDir {
		other += ".zip"
	}
	for _, path := range []string{tx.WorkDir, tx.FinalDir + ".zip.partial", other} {
		if _, err := os.Lstat(path); !os.IsNotExist(err) {
			t.Fatalf("rejected transaction left owned staging or created other final output: %s: %v", path, err)
		}
	}
}

func TestCommitRejectsZIPCreatedAfterBegin(t *testing.T) {
	for _, kind := range []string{"empty_file", "file"} {
		t.Run(kind, func(t *testing.T) {
			final := filepath.Join(t.TempDir(), "artifact")
			tx := newPartialTransaction(t, final)
			destination := final + ".zip"
			before := createPartialConflict(t, destination, kind)
			got, err := tx.Commit()
			if err == nil {
				data, readErr := os.ReadFile(destination)
				if readErr != nil {
					t.Fatal(readErr)
				}
				want := partialOwnerData
				if kind == "empty_file" {
					want = ""
				}
				t.Fatalf("late final ZIP was overwritten: audit_passed=%t owner_bytes_changed=%t", got.Audit.Passed, string(data) != want)
			}
			assertDestinationAdmission(t, tx, destination, got, err)
			assertPartialPreserved(t, destination, kind, before)
		})
	}
}

func TestCommitDestinationAdmissionBranches(t *testing.T) {
	for _, tc := range []struct {
		zip  bool
		kind string
	}{
		{false, "empty_file"},
		{false, "file"},
		{false, "empty_directory"},
		{false, "nonempty_directory"},
		{true, "empty_directory"},
		{true, "nonempty_directory"},
	} {
		t.Run(fmt.Sprintf("zip_%t_%s", tc.zip, tc.kind), func(t *testing.T) {
			final := filepath.Join(t.TempDir(), "artifact")
			tx := newPartialTransaction(t, final)
			destination := final
			if tc.zip {
				destination += ".zip"
			}
			before := createPartialConflict(t, destination, tc.kind)
			got, err := tx.Commit()
			assertDestinationAdmission(t, tx, destination, got, err)
			assertPartialPreserved(t, destination, tc.kind, before)
		})
	}
}

func TestCommitDestinationAbsenceControls(t *testing.T) {
	for _, unrelated := range []bool{false, true} {
		t.Run(fmt.Sprintf("unrelated_zip_%t", unrelated), func(t *testing.T) {
			final := filepath.Join(t.TempDir(), "artifact")
			tx := newPartialTransaction(t, final)
			other := filepath.Join(filepath.Dir(final), "other.zip")
			var before os.FileInfo
			if unrelated {
				before = createPartialConflict(t, other, "file")
			}
			got, err := tx.Commit()
			if err != nil || !got.Audit.Passed || got.Audit.FilesVerified != 1 || got.Directory != final || got.ZIP != final+".zip" || !tx.closed {
				t.Fatalf("destination absence control changed: %+v err=%v", got, err)
			}
			if err := VerifyExtracted(got.Directory); err != nil {
				t.Fatal(err)
			}
			for _, path := range []string{tx.WorkDir, final + ".zip.partial"} {
				if _, err := os.Lstat(path); !os.IsNotExist(err) {
					t.Fatalf("successful transaction left staging output: %s: %v", path, err)
				}
			}
			if unrelated {
				assertPartialPreserved(t, other, "file", before)
			}
		})
	}
}
