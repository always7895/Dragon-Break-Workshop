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
