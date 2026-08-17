package policysync

import (
	"path/filepath"
	"runtime"
	"testing"
)

// This test validates the actual packaged repository root, not only synthetic
// fixtures. RC11 escaped the fixture-only tests because buildinfo.Version was
// advanced while supervisor-policy.json and the PowerShell 5.1 gate remained
// pinned to RC10. Keeping this integration assertion prevents that class of
// release drift from recurring.
func TestPackagedRootHasExactPolicyIdentityParity(t *testing.T) {
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	root := filepath.Clean(filepath.Join(filepath.Dir(file), "..", ".."))
	if err := Validate(root); err != nil {
		t.Fatalf("packaged root policy identity parity failed: %v", err)
	}
}
