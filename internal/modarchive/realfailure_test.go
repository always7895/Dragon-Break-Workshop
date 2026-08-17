package modarchive

import (
	"os"
	"path/filepath"
	"testing"
)

func TestRealFailurePointsExactEightUnique(t *testing.T) {
	points := RealFailurePoints()
	if len(points) != 8 {
		t.Fatalf("got %d points", len(points))
	}
	seen := map[FailurePoint]bool{}
	for _, p := range points {
		if p == FailNone {
			t.Fatal("NONE cannot be a failure point")
		}
		if seen[p] {
			t.Fatalf("duplicate failure point: %s", p)
		}
		seen[p] = true
	}
	for _, required := range []FailurePoint{
		FailAfterModDir, FailAfterFirstFile, FailExtractionHalfway, FailAfterExtraction,
		FailAfterModlist, FailValidation, FailProcessInterrupt, FailRollbackInterrupt,
	} {
		if !seen[required] {
			t.Fatalf("missing failure point: %s", required)
		}
	}
}

func TestRemoveRecoveryJournal(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "case")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	p := filepath.Join(dir, "journal.json")
	if err := os.WriteFile(p, []byte("{}\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := removeRecoveryJournal(p); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Lstat(p); !os.IsNotExist(err) {
		t.Fatalf("journal still exists: %v", err)
	}
}

func TestRealFailureMatrixMarkdown(t *testing.T) {
	r := RealMO2FailureMatrixReport{Passed: true, ScenariosPassed: 8, RealMO2WriteScope: "DISPOSABLE_CANARY_ONLY", AllExpectedFailuresRolledBack: true, AllMO2WriteSetsWithinAllowed: true, AllProtectedTargetsUnchanged: true, AllRecoveryJournalsRemoved: true}
	md := RealMO2FailureMatrixMarkdown(r)
	if md == "" {
		t.Fatal("empty markdown")
	}
}
