package v450rc7failure

import (
	"path/filepath"
	"runtime"
	"testing"
)

func sourceRoot(t *testing.T) string {
	t.Helper()
	_, f, _, _ := runtime.Caller(0)
	return filepath.Clean(filepath.Join(filepath.Dir(f), "..", ".."))
}

func TestVerifyAcceptedRC7FailureArtifact(t *testing.T) {
	r, err := Verify(sourceRoot(t))
	if err != nil {
		t.Fatal(err)
	}
	if !r.Passed || !r.FailedAfterCandidateRepositoryWrite || !r.FailedBeforeFormalProfileWrite || !r.RC7RerunProhibited {
		t.Fatalf("unexpected result: %+v", r)
	}
}
