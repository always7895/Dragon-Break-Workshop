package v450rc11failure

import (
	"path/filepath"
	"runtime"
	"testing"
)

func TestVerifyPackageLocalRC11StaticFailureLock(t *testing.T) {
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	root := filepath.Clean(filepath.Join(filepath.Dir(file), "..", ".."))
	r, err := Verify(root)
	if err != nil {
		t.Fatal(err)
	}
	if !r.Passed || r.RejectedCandidate != "0.2.0-preview.4.5.0.rc.11" || r.Classification != "SUPERVISOR_POLICY_VERSION_PIN_DRIFT" || r.SupersededBy != "0.2.0-preview.4.5.0.rc.11.1" || r.TargetExecution != "PROHIBITED" {
		t.Fatalf("unexpected result: %+v", r)
	}
}
