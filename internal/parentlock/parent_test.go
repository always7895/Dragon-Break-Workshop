package parentlock

import "testing"

func TestPinnedIdentities(t *testing.T) {
	if len(ParentSHA256) != 64 || len(AcceptedRuntimeSHA256) != 64 || len(AcceptedSourceSHA256) != 64 || len(AcceptedExecutableSHA256) != 64 {
		t.Fatal("invalid pinned SHA256")
	}
}
