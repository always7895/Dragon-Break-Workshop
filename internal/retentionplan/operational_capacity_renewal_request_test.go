package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"
)

func event152ValidClosureFixture(t *testing.T) []byte {
	t.Helper()
	hash := strings.Repeat("A", 64)
	closure := OperationalCapacityDevelopmentClosure{
		SchemaVersion:                     OperationalCapacityDevelopmentClosureSchemaVersion,
		Event:                             OperationalCapacityDevelopmentClosureEventNumber,
		ParentEvent:                       OperationalCapacityDevelopmentClosureParentEventNumber,
		Event148ApplicationDocumentSHA256: hash,
		Event149RequestDocumentSHA256:     hash,
		Event150AuthorizationEvidenceDocumentSHA256:    hash,
		Event150AuthorizationAdmissionDocumentSHA256:   hash,
		Event150AuthorizationAdmissionSHA256:           hash,
		Event149RequestSHA256:                          hash,
		Event148AdmissionSHA256:                        hash,
		AuthorizedOperationalCapacityBytes:             4096,
		PlanningSubjectSHA256:                          hash,
		ClosureUnix:                                    1000,
		ExactAuthorizationAdmissionBinding:             true,
		ExactAuthorizationChainReconstructed:           true,
		FullAuthorizedCapacityPreserved:                true,
		AuthorizationEvidenceAdmissibilityPreserved:    true,
		OperationalCapacityDevelopmentChainClosed:      true,
		ExternalAuthorizationFreshnessExtended:         false,
		FreshOperationalAuthorizationRequiredBeforeUse: true,
		OperationalCapacityUseAuthorized:               false,
		CapacityUsableForInstallation:                  false,
		RuntimeCapacityClaimed:                         false,
		ProductionCapacityAuthorized:                   false,
		FilesystemObservationPerformedByGate:           false,
		FilesystemMutationAuthorizedByGate:             false,
		RuntimeActionAuthorizedByGate:                  false,
		DeletionAuthorizedByGate:                       false,
		ExplicitPolicyChangeRequired:                   true,
		SeparateOperationalCapacityUseGateRequired:     true,
		DevelopmentEvidenceOnly:                        true,
		PlanningOnly:                                   true,
		ProductionScopeIncluded:                        false,
		Safety:                                         SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	closure.ClosureSHA256 = operationalCapacityDevelopmentClosureIdentity(closure)
	raw, err := json.Marshal(closure)
	if err != nil {
		t.Fatalf("marshal Event151 closure fixture: %v", err)
	}
	return raw
}

func TestBuildOperationalCapacityRenewalRequestAcceptsExactClosedDevelopmentChain(t *testing.T) {
	raw := event152ValidClosureFixture(t)
	got, err := BuildOperationalCapacityRenewalRequest(raw, 1010, 60)
	if err != nil {
		t.Fatalf("build renewal request: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityRenewalRequestSchemaVersion || got.Event != 152 || got.ParentEvent != 151 {
		t.Fatal("unexpected Event152 request identity")
	}
	if got.Event151ClosureDocumentSHA256 != upperSHA256Bytes(raw) || got.AuthorizedOperationalCapacityBytes != 4096 || got.RequestUnix != 1010 || got.ExpiresUnix != 1070 {
		t.Fatal("Event152 request did not preserve exact closure accounting")
	}
	if !got.ExactEvent151ClosureBinding || !got.FullAuthorizedCapacityPreserved || !got.FreshExternalAuthorizationRequired || !got.IndependentReviewRequired || !got.ExplicitPolicyChangeRequiredBeforeOperationalUse || !got.RequestAdmissibleAsDevelopmentEvidence {
		t.Fatal("Event152 request omitted required fail-closed prerequisites")
	}
	if got.OperationalCapacityUseAuthorized || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event152 request widened operational authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.RequestSHA256) || got.RequestSHA256 != operationalCapacityRenewalRequestIdentity(got) {
		t.Fatal("Event152 request development identity is invalid")
	}
	again, err := BuildOperationalCapacityRenewalRequest(raw, 1010, 60)
	if err != nil || again != got {
		t.Fatal("Event152 request is not deterministic")
	}
}

func TestBuildOperationalCapacityRenewalRequestRejectsDriftAndInvalidWindow(t *testing.T) {
	raw := event152ValidClosureFixture(t)
	if _, err := BuildOperationalCapacityRenewalRequest(raw, 999, 60); err == nil {
		t.Fatal("accepted request before Event151 closure")
	}
	if _, err := BuildOperationalCapacityRenewalRequest(raw, 1010, 0); err == nil {
		t.Fatal("accepted zero request TTL")
	}
	if _, err := BuildOperationalCapacityRenewalRequest(raw, 1010, OperationalCapacityRenewalRequestMaxTTLSeconds+1); err == nil {
		t.Fatal("accepted oversized request TTL")
	}

	var closure OperationalCapacityDevelopmentClosure
	if err := json.Unmarshal(raw, &closure); err != nil {
		t.Fatalf("decode fixture: %v", err)
	}
	closure.AuthorizedOperationalCapacityBytes++
	drifted, err := json.Marshal(closure)
	if err != nil {
		t.Fatalf("marshal drifted fixture: %v", err)
	}
	if _, err := BuildOperationalCapacityRenewalRequest(drifted, 1010, 60); err == nil {
		t.Fatal("accepted semantically drifted Event151 closure")
	}
}

func TestBuildOperationalCapacityRenewalRequestRejectsUnknownClosureField(t *testing.T) {
	raw := event152ValidClosureFixture(t)
	var doc map[string]any
	if err := json.Unmarshal(raw, &doc); err != nil {
		t.Fatalf("decode fixture: %v", err)
	}
	doc["unexpected_field"] = true
	unknown, err := json.Marshal(doc)
	if err != nil {
		t.Fatalf("marshal unknown-field fixture: %v", err)
	}
	if _, err := BuildOperationalCapacityRenewalRequest(unknown, 1010, 60); err == nil {
		t.Fatal("accepted unknown Event151 closure field")
	}
}
