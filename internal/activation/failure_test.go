package activation

import "testing"

func TestActivationFailurePointsExactEightUnique(t *testing.T) {
	pts := ActivationFailurePoints()
	if len(pts) != 8 {
		t.Fatalf("got %d", len(pts))
	}
	seen := map[ActivationFailurePoint]bool{}
	for _, p := range pts {
		if p == "" || seen[p] {
			t.Fatalf("invalid/duplicate %q", p)
		}
		seen[p] = true
	}
	for _, p := range []ActivationFailurePoint{FailAfterQualificationModDir, FailAfterFirstModFile, FailAfterQualificationModExtraction, FailAfterQualificationProfileClone, FailAfterActivationModlistWrite, FailActivationValidation, FailActivationProcessInterrupt, FailActivationRollbackInterrupt} {
		if !seen[p] {
			t.Fatalf("missing %s", p)
		}
	}
}
func TestFailureTxIDDeterministicHex(t *testing.T) {
	a := failureTxID("ABC", 0, FailAfterQualificationModDir)
	b := failureTxID("ABC", 0, FailAfterQualificationModDir)
	if a != b || len(a) != 12 {
		t.Fatalf("bad txid %q %q", a, b)
	}
	if a == failureTxID("ABC", 1, FailAfterQualificationModDir) {
		t.Fatal("scenario index not bound")
	}
}
func TestActivationFailureMatrixMarkdown(t *testing.T) {
	s := ActivationFailureMatrixMarkdown(ActivationFailureMatrixReport{Passed: true, ScenarioCount: 8, ScenariosPassed: 8, RecoveryUsedScenarios: 2})
	if s == "" {
		t.Fatal("empty markdown")
	}
}
