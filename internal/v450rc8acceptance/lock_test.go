package v450rc8acceptance

import (
	"path/filepath"
	"runtime"
	"testing"
)

func TestVerifyPackageLocalRC8Acceptance(t *testing.T) {
	_, file, _, _ := runtime.Caller(0)
	root := filepath.Clean(filepath.Join(filepath.Dir(file), "..", ".."))
	r, c, err := Verify(root)
	if err != nil {
		t.Fatal(err)
	}
	if !r.Passed || !c.Passed || r.ManifestFilesVerified != 6 || !r.BuildCheckpointVerified || !r.FinalSumsVerified {
		t.Fatalf("unexpected acceptance result: %+v", r)
	}
}
