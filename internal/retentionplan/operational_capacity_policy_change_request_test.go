package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"
)

func event155ValidBlockadeFixture() OperationalCapacityUseBlockade {
	blockade := OperationalCapacityUseBlockade{
		SchemaVersion:                              OperationalCapacityUseBlockadeSchemaVersion,
		Event:                                      OperationalCapacityUseBlockadeEventNumber,
		ParentEvent:                                OperationalCapacityUseBlockadeParentEventNumber,
		Event153AdmissionDocumentSHA256:            strings.Repeat("A", 64),
		Event153AdmissionSHA256:                    strings.Repeat("B", 64),
		PlanningSubjectSHA256:                      strings.Repeat("C", 64),
		AuthorizedOperationalCapacityBytes:         8 * 1024 * 1024 * 1024,
		UpstreamAuthorizationEvidenceAdmissible:    true,
		UpstreamAuthorizationFreshnessExtended:     false,
		ExplicitPolicyChangeStillRequired:          true,
		FreshOperationalUseAuthorizationRequired:   true,
		SeparateOperationalCapacityUseGateRequired: true,
		OperationalCapacityUseAuthorized:           false,
		CapacityUsableForInstallation:              false,
		RuntimeCapacityClaimed:                     false,
		ProductionCapacityAuthorized:               false,
		FilesystemObservationPerformedByGate:       false,
		FilesystemMutationAuthorizedByGate:         false,
		RuntimeActionAuthorizedByGate:              false,
		DeletionAuthorizedByGate:                   false,
		DevelopmentEvidenceOnly:                    true,
		PlanningOnly:                               true,
		ProductionScopeIncluded:                    false,
		Safety:                                     SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	blockade.BlockadeSHA256 = operationalCapacityUseBlockadeIdentity(blockade)
	return blockade
}

func TestBuildOperationalCapacityPolicyChangeRequestAcceptsExactBlockadeWithoutGrantingAuthority(t *testing.T) {
	blockade := event155ValidBlockadeFixture()
	raw, err := json.Marshal(blockade)
	if err != nil {
		t.Fatal(err)
	}
	request, err := BuildOperationalCapacityPolicyChangeRequest(raw, 1_800_000_000, 60)
	if err != nil {
		t.Fatalf("build Event155 policy-change request: %v", err)
	}
	if request.SchemaVersion != OperationalCapacityPolicyChangeRequestSchemaVersion || request.Event != 155 || request.ParentEvent != 154 {
		t.Fatal("unexpected Event155 request identity")
	}
	if request.Event154BlockadeDocumentSHA256 != upperSHA256Bytes(raw) || request.Event154BlockadeSHA256 != blockade.BlockadeSHA256 || request.PlanningSubjectSHA256 != blockade.PlanningSubjectSHA256 || request.AuthorizedOperationalCapacityBytes != blockade.AuthorizedOperationalCapacityBytes {
		t.Fatal("Event155 request did not preserve exact Event154 blockade accounting")
	}
	if request.ExpiresUnix-request.RequestUnix != 60 || request.RequestedPolicyScope != OperationalCapacityPolicyChangeRequestedScope {
		t.Fatal("Event155 request window or requested policy scope drifted")
	}
	if !request.ExactEvent154BlockadeBinding || request.UpstreamAuthorizationFreshnessExtended || !request.ExplicitPolicyDecisionRequired || !request.FreshOperationalUseAuthorizationStillRequired || !request.IndependentPolicyDecisionRequired || !request.IndependentOperationalAuthorizationReviewNeeded || !request.SeparateOperationalCapacityUseGateRequired || !request.RequestAdmissibleAsDevelopmentEvidence {
		t.Fatal("Event155 request fail-closed prerequisites are incomplete")
	}
	if request.PolicyChangeGrantedByGate || request.OperationalCapacityUseAuthorized || request.CapacityUsableForInstallation || request.RuntimeCapacityClaimed || request.ProductionCapacityAuthorized || request.FilesystemObservationPerformedByGate || request.FilesystemMutationAuthorizedByGate || request.RuntimeActionAuthorizedByGate || request.DeletionAuthorizedByGate || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		t.Fatal("Event155 request widened operational authority")
	}
	if !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.RequestSHA256 != operationalCapacityPolicyChangeRequestIdentity(request) {
		t.Fatal("Event155 request development or semantic identity boundary is invalid")
	}
}

func TestBuildOperationalCapacityPolicyChangeRequestRejectsBlockadeDriftAndAuthorityWidening(t *testing.T) {
	blockade := event155ValidBlockadeFixture()
	blockade.AuthorizedOperationalCapacityBytes++
	raw, _ := json.Marshal(blockade)
	if _, err := BuildOperationalCapacityPolicyChangeRequest(raw, 1_800_000_000, 60); err == nil {
		t.Fatal("accepted Event154 blockade with semantic identity drift")
	}

	blockade = event155ValidBlockadeFixture()
	blockade.OperationalCapacityUseAuthorized = true
	blockade.BlockadeSHA256 = operationalCapacityUseBlockadeIdentity(blockade)
	raw, _ = json.Marshal(blockade)
	if _, err := BuildOperationalCapacityPolicyChangeRequest(raw, 1_800_000_000, 60); err == nil {
		t.Fatal("accepted Event154 blockade that already widened operational authority")
	}
}

func TestBuildOperationalCapacityPolicyChangeRequestRejectsUnknownFieldsAndInvalidWindow(t *testing.T) {
	blockade := event155ValidBlockadeFixture()
	raw, _ := json.Marshal(blockade)
	var object map[string]any
	if err := json.Unmarshal(raw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected"] = true
	withUnknown, _ := json.Marshal(object)
	if _, err := BuildOperationalCapacityPolicyChangeRequest(withUnknown, 1_800_000_000, 60); err == nil {
		t.Fatal("accepted Event154 blockade with unknown field")
	}

	for _, tc := range []struct {
		name        string
		requestUnix int64
		ttl         int64
	}{
		{name: "zero request time", requestUnix: 0, ttl: 60},
		{name: "zero ttl", requestUnix: 1_800_000_000, ttl: 0},
		{name: "ttl too large", requestUnix: 1_800_000_000, ttl: OperationalCapacityPolicyChangeRequestMaxTTLSeconds + 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if _, err := BuildOperationalCapacityPolicyChangeRequest(raw, tc.requestUnix, tc.ttl); err == nil {
				t.Fatal("accepted invalid Event155 request window")
			}
		})
	}
}
