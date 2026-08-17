package v440finalacceptance

import (
	"path/filepath"
	"testing"
)

func TestVerifyBundledFinalLock(t *testing.T) {
	root := filepath.Join("..", "..")
	r, err := Verify(root)
	if err != nil {
		t.Fatal(err)
	}
	if !r.Passed || r.FinalValidationChecks != 138 {
		t.Fatalf("unexpected result: %+v", r)
	}
}
