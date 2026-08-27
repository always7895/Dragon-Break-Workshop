package retentionplan

import (
	"reflect"
	"testing"
)

func validEvent144DeferredReclaimLedgerFixture(t *testing.T) DeferredReclaimLedger {
	t.Helper()
	readiness, closure := validEvent143ReadinessAndClosureFixture()
	ledger, err := BuildDeferredReclaimLedger(closure, readiness, deferredReclaimCandidatesFixture())
	if err != nil {
		t.Fatalf("BuildDeferredReclaimLedger: %v", err)
	}
	return ledger
}

func TestBuildPostDeleteEvidenceRequestKeepsCapacityCreditAtZero(t *testing.T) {
	ledger := validEvent144DeferredReclaimLedgerFixture(t)
	request, err := BuildPostDeleteEvidenceRequest(ledger)
	if err != nil {
		t.Fatalf("BuildPostDeleteEvidenceRequest: %v", err)
	}
	if request.SchemaVersion != PostDeleteEvidenceRequestSchemaVersion || request.Event != PostDeleteEvidenceEventNumber || request.ParentEvent != PostDeleteEvidenceParentEventNumber {
		t.Fatal("unexpected post-delete evidence request identity")
	}
	if request.Event144DeferredReclaimSHA256 != ledger.LedgerSHA256 || request.ItemCount != ledger.ItemCount || request.ExpectedReclaimBytes != ledger.ExpectedReclaimBytes {
		t.Fatal("post-delete evidence request lost exact Event144 binding")
	}
	if request.ConfirmedReclaimBytes != 0 || request.CapacityCreditBytes != 0 || request.DeletionObservedByGate || request.FilesystemObservationByGate || request.CapacityCreditAuthorizedByGate {
		t.Fatal("post-delete evidence request granted capacity or observation authority")
	}
	if !request.ExternalDeletionEvidenceRequired || !request.IndependentReviewRequired || request.SyntheticEvidenceAccepted || !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		t.Fatal("post-delete evidence request governance boundary is incomplete")
	}
	for _, item := range request.Items {
		if item.RequiredEvidenceKind != PostDeleteEvidenceKind || item.ExpectedReclaimBytes == 0 {
			t.Fatalf("unexpected evidence requirement: %+v", item)
		}
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != postDeleteEvidenceRequestIdentity(request) {
		t.Fatal("post-delete evidence request semantic identity is invalid")
	}
}

func TestBuildPostDeleteEvidenceRequestIsDeterministic(t *testing.T) {
	ledger := validEvent144DeferredReclaimLedgerFixture(t)
	first, err := BuildPostDeleteEvidenceRequest(ledger)
	if err != nil {
		t.Fatalf("first build: %v", err)
	}
	second, err := BuildPostDeleteEvidenceRequest(ledger)
	if err != nil {
		t.Fatalf("second build: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("post-delete evidence request is not deterministic")
	}
}

func TestBuildPostDeleteEvidenceRequestRejectsCapacityOrIdentityDrift(t *testing.T) {
	cases := []struct {
		name   string
		mutate func(*DeferredReclaimLedger)
	}{
		{
			name: "capacity credit",
			mutate: func(ledger *DeferredReclaimLedger) {
				ledger.CapacityCreditBytes = 1
				ledger.CapacityCreditAuthorized = true
			},
		},
		{
			name: "deletion observed",
			mutate: func(ledger *DeferredReclaimLedger) {
				ledger.DeletionObserved = true
			},
		},
		{
			name: "item already credited",
			mutate: func(ledger *DeferredReclaimLedger) {
				ledger.Items[0].ConfirmedReclaimBytes = 1
			},
		},
		{
			name: "unsorted duplicate identity",
			mutate: func(ledger *DeferredReclaimLedger) {
				ledger.Items[1].LogicalArtifactID = ledger.Items[0].LogicalArtifactID
			},
		},
		{
			name: "byte accounting drift",
			mutate: func(ledger *DeferredReclaimLedger) {
				ledger.PendingReclaimBytes++
			},
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			ledger := validEvent144DeferredReclaimLedgerFixture(t)
			tc.mutate(&ledger)
			ledger.LedgerSHA256 = deferredReclaimLedgerIdentity(ledger)
			if _, err := BuildPostDeleteEvidenceRequest(ledger); err == nil {
				t.Fatal("expected fail-closed Event144 drift rejection")
			}
		})
	}
}

func TestBuildPostDeleteEvidenceRequestRejectsSemanticHashDrift(t *testing.T) {
	ledger := validEvent144DeferredReclaimLedgerFixture(t)
	ledger.LedgerSHA256 = deferredReclaimTestHash("tampered-ledger-identity")
	if _, err := BuildPostDeleteEvidenceRequest(ledger); err == nil {
		t.Fatal("expected semantic identity rejection")
	}
}
