package regression

import (
	"os"
	"path/filepath"
	"testing"
)

func TestVerifyFinalRC21AcceptanceFixture(t *testing.T) {
	root, err := filepath.Abs(filepath.Join("..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(root, "fixtures", "v430-final", "final-acceptance-lock.json")); err != nil {
		t.Skip("source fixture not available")
	}
	if err := VerifyFinalRC21Acceptance(root); err != nil {
		t.Fatal(err)
	}
}
