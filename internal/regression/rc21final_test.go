package regression

import (
	"path/filepath"
	"testing"
)

func TestRC21FinalWindowsAcceptance(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	if err := VerifyRC21FinalWindowsAcceptance(root); err != nil {
		t.Fatal(err)
	}
}
