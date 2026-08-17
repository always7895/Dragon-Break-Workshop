package v450rc6acceptance

import (
	"path/filepath"
	"runtime"
	"skyrimmodops/supervisor/internal/jsonx"
	"testing"
)

func TestPackageLocalRC6Acceptance(t *testing.T) {
	_, f, _, _ := runtime.Caller(0)
	root := filepath.Clean(filepath.Join(filepath.Dir(f), "..", ".."))
	var l Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc6-windows-acceptance-lock.json"), 1<<20, &l, true); err != nil {
		t.Fatal(err)
	}
	a, b := verifyCheckpoint(root, l)
	t.Log("checkpoint", a, b, l.ReleaseCheckpoint)
	r, p, err := Verify(root)
	if err != nil {
		t.Fatal(err)
	}
	if !r.Passed || !p.Passed || r.CandidateModName != "_ModOpsFormalActivationCandidate-025bf2b11297" {
		t.Fatal(r, p.Passed)
	}
}
