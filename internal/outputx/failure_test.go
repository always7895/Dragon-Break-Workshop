package outputx

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

func TestCommitFailureMetadata(t *testing.T) {
	for _, tc := range []struct {
		name, phase, publication, cleanup string
	}{
		{"nil", "ADMISSION", "UNKNOWN", "NOT_ATTEMPTED"},
		{"closed", "ADMISSION", "UNKNOWN", "NOT_ATTEMPTED"},
		{"empty", "PREPARE", "NOT_PUBLISHED", "UNPROVEN"},
		{"reserved_manifest", "PREPARE", "NOT_PUBLISHED", "UNPROVEN"},
		{"missing_workdir", "PREPARE", "NOT_PUBLISHED", "UNPROVEN"},
		{"destination_conflict", "ADMISSION", "NOT_PUBLISHED", "UNPROVEN"},
		{"partial_conflict", "ZIP_CREATE", "NOT_PUBLISHED", "UNPROVEN"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			final := filepath.Join(t.TempDir(), "artifact")
			var tx *Transaction
			var before os.FileInfo
			var conflict, wantText string
			if tc.name != "nil" {
				var err error
				tx, err = Begin(final, "FAILURE_DIAGNOSTICS_TEST")
				if err != nil {
					t.Fatal(err)
				}
				var abort func() = tx.Abort // Preserve method-value compatibility.
				t.Cleanup(abort)
			}
			switch tc.name {
			case "nil":
				wantText = "artifact transaction is closed"
			case "closed":
				tx.Abort()
				wantText = "artifact transaction is closed"
			case "empty":
				wantText = "refusing to publish an empty artifact"
			case "reserved_manifest":
				if err := os.WriteFile(filepath.Join(tx.WorkDir, ManifestName), []byte("synthetic reserved file\n"), 0o600); err != nil {
					t.Fatal(err)
				}
				wantText = "caller must not create reserved " + ManifestName
			case "missing_workdir":
				if err := os.Remove(tx.WorkDir); err != nil {
					t.Fatal(err)
				}
			case "destination_conflict":
				conflict = final
				before = createPartialConflict(t, conflict, "file")
				wantText = "artifact destination already exists at commit: " + final
			case "partial_conflict":
				if err := os.WriteFile(filepath.Join(tx.WorkDir, "safe.txt"), []byte("synthetic payload\n"), 0o600); err != nil {
					t.Fatal(err)
				}
				conflict = final + ".zip.partial"
				before = createPartialConflict(t, conflict, "file")
			}
			got, err := tx.Commit()
			if err == nil || !reflect.DeepEqual(got, Published{}) {
				t.Fatalf("failure precondition: got=%+v err=%v", got, err)
			}
			if wantText != "" && err.Error() != wantText {
				t.Fatalf("diagnostic changed: %q want %q", err.Error(), wantText)
			}
			if tc.name == "missing_workdir" {
				var pathErr *os.PathError
				if !errors.Is(err, os.ErrNotExist) || !errors.As(err, &pathErr) || pathErr.Path != tx.WorkDir {
					t.Fatalf("missing workdir cause lost: %v", err)
				}
			}
			if tc.name == "partial_conflict" {
				var pathErr *os.PathError
				if !errors.Is(err, os.ErrExist) || !errors.As(err, &pathErr) || pathErr.Path != conflict || pathErr.Op != "open" {
					t.Fatalf("partial conflict cause lost: %v", err)
				}
			}
			if conflict != "" {
				assertPartialPreserved(t, conflict, "file", before)
			}
			var failure TransactionFailure
			if !errors.As(err, &failure) {
				t.Fatalf("commit returned unstructured failure: case=%s error=%q", tc.name, err.Error())
			}
			snapshot := failure.Snapshot()
			if snapshot.Phase != tc.phase || snapshot.Publication != tc.publication || snapshot.Cleanup != tc.cleanup || snapshot.Primary != err.Error() || len(snapshot.Secondary) != 0 {
				t.Fatalf("unexpected failure snapshot: %+v", snapshot)
			}
			causes := failure.Unwrap()
			if len(causes) != 1 || causes[0] == nil || causes[0].Error() != err.Error() {
				t.Fatal("primary cause not retained")
			}
			if tx != nil && !tx.closed {
				t.Fatal("original failure close behavior changed")
			}
		})
	}
}

func TestTransactionFailureCauseControls(t *testing.T) {
	primary := errors.New("synthetic primary")
	secondary := &os.PathError{Op: "remove", Path: "synthetic-owned-entry", Err: os.ErrPermission}
	for _, tc := range []struct {
		name        string
		primary     error
		secondary   []error
		wantMessage string
		wantCauses  []error
	}{
		{"no_causes", nil, nil, "artifact transaction failed", nil},
		{"primary", primary, nil, primary.Error(), []error{primary}},
		{"empty_primary_message", errors.New(""), nil, "", nil},
		{"secondary_only", nil, []error{nil, secondary, nil}, "artifact transaction failed", []error{secondary}},
		{"multiple", primary, []error{nil, secondary, primary, nil}, primary.Error(), []error{primary, secondary, primary}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			f := newTransactionFailure("PREPARE", "NOT_PUBLISHED", "UNPROVEN", tc.primary, tc.secondary...)
			if f.Error() != tc.wantMessage {
				t.Fatalf("message: %q", f.Error())
			}
			want := tc.wantCauses
			if tc.name == "empty_primary_message" {
				want = []error{tc.primary}
			}
			if !reflect.DeepEqual(f.Unwrap(), want) {
				t.Fatalf("cause ordering/nil filtering changed: %v", f.Unwrap())
			}
			for _, cause := range want {
				if !errors.Is(f, cause) {
					t.Fatal("cause identity lost")
				}
			}
			if tc.name == "multiple" || tc.name == "secondary_only" {
				var pathErr *os.PathError
				if !errors.As(fmt.Errorf("wrapper: %w", f), &pathErr) || pathErr != secondary || !errors.Is(f, os.ErrPermission) {
					t.Fatal("secondary typed/underlying cause lost")
				}
			}
		})
	}
}

func TestTransactionFailureStateNormalization(t *testing.T) {
	for _, tc := range []struct {
		name, phase, publication, cleanup, wantPhase, wantPublication, wantCleanup string
	}{
		{"admission", "ADMISSION", "UNKNOWN", "NOT_ATTEMPTED", "ADMISSION", "UNKNOWN", "NOT_ATTEMPTED"},
		{"prepare", "PREPARE", "NOT_PUBLISHED", "UNPROVEN", "PREPARE", "NOT_PUBLISHED", "UNPROVEN"},
		{"zip_create", "ZIP_CREATE", "NOT_PUBLISHED", "UNPROVEN", "ZIP_CREATE", "NOT_PUBLISHED", "UNPROVEN"},
		{"zip_audit", "ZIP_AUDIT", "NOT_PUBLISHED", "UNPROVEN", "ZIP_AUDIT", "NOT_PUBLISHED", "UNPROVEN"},
		{"first_move", "MOVE_DIRECTORY", "UNKNOWN", "UNPROVEN", "MOVE_DIRECTORY", "UNKNOWN", "UNPROVEN"},
		{"second_move", "MOVE_ZIP", "DIRECTORY_TRANSITION_RECORDED", "RETAINED", "MOVE_ZIP", "DIRECTORY_TRANSITION_RECORDED", "RETAINED"},
		{"final_verify", "FINAL_VERIFY", "BOTH_TRANSITIONS_RECORDED", "UNPROVEN", "FINAL_VERIFY", "BOTH_TRANSITIONS_RECORDED", "UNPROVEN"},
		{"cleanup_label_only", "ABORT", "NOT_PUBLISHED", "VERIFIED_CLEAN", "ABORT", "NOT_PUBLISHED", "VERIFIED_CLEAN"},
		{"missing", "", "", "", "UNKNOWN", "UNKNOWN", "UNPROVEN"},
		{"unknown", "future", "pass", "clean", "UNKNOWN", "UNKNOWN", "UNPROVEN"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			f := newTransactionFailure(tc.phase, tc.publication, tc.cleanup, errors.New("synthetic state label"))
			s := f.Snapshot()
			if s.Phase != tc.wantPhase || s.Publication != tc.wantPublication || s.Cleanup != tc.wantCleanup {
				t.Fatalf("state normalization: %+v", s)
			}
			// A recognized cleanup label in a synthetic value is not FS evidence.
			var err error = f
			if err == nil {
				t.Fatal("metadata label promoted failure to success")
			}
		})
	}
	var zero TransactionFailure
	if zero.Error() == "" || zero.Unwrap() != nil || !reflect.DeepEqual(zero.Snapshot(), FailureSnapshot{Phase: "UNKNOWN", Publication: "UNKNOWN", Cleanup: "UNPROVEN"}) {
		t.Fatal("zero value did not fail closed")
	}
}

type mutableFailureCause struct{ message string }

func (e *mutableFailureCause) Error() string { return e.message }

func TestTransactionFailureSnapshotIsolation(t *testing.T) {
	primary := &mutableFailureCause{message: "synthetic original primary"}
	secondary := &mutableFailureCause{message: "synthetic original secondary"}
	input := []error{secondary}
	f := newTransactionFailure("PREPARE", "NOT_PUBLISHED", "UNPROVEN", primary, input...)
	want := f.Snapshot()
	input[0] = errors.New("replaced caller input")
	copy := f.Snapshot()
	copy.Phase, copy.Publication, copy.Cleanup, copy.Primary = "forged", "forged", "forged", "forged"
	copy.Secondary[0] = "forged"
	copy.Secondary = append(copy.Secondary, "extra")
	causes := f.Unwrap()
	causes[0], causes[1] = nil, errors.New("replaced unwrap slice")
	primary.message, secondary.message = "changed underlying primary", "changed underlying secondary"
	if !reflect.DeepEqual(f.Snapshot(), want) || f.Error() != want.Primary {
		t.Fatal("recorded metadata/text was mutable")
	}
	if !errors.Is(f, primary) || !errors.Is(f, secondary) {
		t.Fatal("cause identity was lost")
	}
	var original *mutableFailureCause
	if !errors.As(f, &original) || original != primary || original.Error() != "changed underlying primary" {
		t.Fatal("test must disclose that cause objects are not deep-frozen")
	}
	var extracted TransactionFailure
	if !errors.As(fmt.Errorf("wrapper: %w", f), &extracted) {
		t.Fatal("value error not discoverable")
	}
	extracted = TransactionFailure{} // Assigning the extracted copy must not change f.
	if !reflect.DeepEqual(f.Snapshot(), want) {
		t.Fatal("extracted value aliased original metadata")
	}
}

func TestTransactionFailureWrappingCompatibility(t *testing.T) {
	cause := errors.New("synthetic wrapped cause")
	f := newTransactionFailure("MOVE_ZIP", "DIRECTORY_TRANSITION_RECORDED", "UNPROVEN", cause)
	for _, name := range []string{"direct", "percent_w", "joined"} {
		t.Run(name, func(t *testing.T) {
			var returned error = f
			if name == "percent_w" {
				returned = fmt.Errorf("publish: %w", f)
			}
			if name == "joined" {
				returned = errors.Join(errors.New("synthetic other cause"), f)
			}
			// Models the observed error-only return shape; does not call discovery,
			// qualification, supervisor execution, or runtime command entry points.
			forward := func(err error) (Published, error) { return Published{}, err }
			pub, err := forward(returned)
			var got TransactionFailure
			if !reflect.DeepEqual(pub, Published{}) || !errors.Is(err, cause) || !errors.As(err, &got) || !reflect.DeepEqual(got.Snapshot(), f.Snapshot()) {
				t.Fatal("error-only wrapper lost diagnostic value")
			}
		})
	}
}

func TestCommitFailureSuccessAndCallbackControl(t *testing.T) {
	tx := newPartialTransaction(t, filepath.Join(t.TempDir(), "artifact"))
	var callback func() = tx.Abort
	t.Cleanup(callback)
	pub, err := tx.Commit()
	if err != nil || !pub.Audit.Passed || pub.Audit.FilesVerified != 1 || !tx.closed {
		t.Fatalf("success changed: %+v %v", pub, err)
	}
	if err := VerifyExtracted(pub.Directory); err != nil {
		t.Fatal(err)
	}
	callback()
	if err := VerifyExtracted(pub.Directory); err != nil {
		t.Fatal("closed callback removed publication")
	}
}
