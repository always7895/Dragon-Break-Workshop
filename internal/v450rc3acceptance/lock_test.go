package v450rc3acceptance

import "testing"

func TestLockIdentityConstants(t *testing.T) {
	if maxEvidenceMemberBytes < 1024 {
		t.Fatal("evidence bound too small")
	}
}
