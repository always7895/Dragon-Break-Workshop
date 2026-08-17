package v450rc5acceptance

import (
	"path/filepath"
	"testing"
)

func TestEvidenceBound(t *testing.T) {
	if maxEvidenceMemberBytes != 16*1024*1024 {
		t.Fatal("unexpected evidence bound")
	}
}

func TestPackageLocalRC5AcceptanceCheckpointVerifies(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	r, report, err := Verify(root)
	if err != nil {
		t.Fatal(err)
	}
	if !r.Passed || !report.Passed || r.ScenarioCount != 8 || r.ScenariosPassed != 8 || r.RecoveryUsedScenarios != 2 {
		t.Fatalf("unexpected RC5 acceptance result: %+v / %+v", r, report)
	}
}
