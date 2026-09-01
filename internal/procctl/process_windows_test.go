//go:build windows

package procctl

import "testing"

func TestExpandKnownDescendantsRetainsExitedParentLineage(t *testing.T) {
	known := map[int]bool{100: true, 200: true}
	parents := map[int]int{
		300: 200,
		400: 300,
		500: 999,
	}
	expandKnownDescendants(known, parents)
	for _, pid := range []int{100, 200, 300, 400} {
		if !known[pid] {
			t.Fatalf("expected PID %d in retained lineage: %+v", pid, known)
		}
	}
	if known[500] {
		t.Fatalf("unrelated PID entered retained lineage: %+v", known)
	}
}

func TestKnownProcessesAliveUsesRetainedLineageSet(t *testing.T) {
	known := map[int]bool{100: true, 200: true, 300: true}
	parents := map[int]int{
		100: 1,
		300: 200,
		900: 1,
	}
	alive := knownProcessesAlive(known, parents)
	if len(alive) != 2 || alive[0] != 100 || alive[1] != 300 {
		t.Fatalf("unexpected known-live process set: %v", alive)
	}
}

func TestHasAncestorCreatedAfterBaselineRejectsStalePIDReuseLineage(t *testing.T) {
	rootPID := 23260
	parents := map[int]int{
		17548: rootPID,
		17624: 17548,
		17644: 17624,
	}
	baseline := map[int]int{
		17548: rootPID,
		17624: 17548,
		17644: 17624,
	}
	if hasAncestorCreatedAfterBaseline(17644, rootPID, parents, baseline) {
		t.Fatal("stale pre-launch parent lineage was accepted after root PID reuse")
	}
}

func TestHasAncestorCreatedAfterBaselineAcceptsFreshLineage(t *testing.T) {
	rootPID := 100
	parents := map[int]int{
		200: rootPID,
		300: 200,
	}
	if !hasAncestorCreatedAfterBaseline(300, rootPID, parents, map[int]int{}) {
		t.Fatal("fresh post-launch descendant lineage was rejected")
	}
}
