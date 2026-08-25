package modexpansion

import (
	"strings"
	"testing"
)

func TestMasterStrictExpansionBindsPressureEvidence(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)

	plan, err := PlanExpansionDeltaMasterStrict(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("PlanExpansionDeltaMasterStrict: %v", err)
	}
	if plan.SchemaVersion != PressureBoundExpansionPlanSchemaVersion || plan.ExpansionPlan.SchemaVersion != ExpansionPlanSchemaVersion {
		t.Fatalf("master strict path did not return the pressure-bound plan: %#v", plan)
	}
	if plan.HardwarePressureSHA256 != pressure.PressureSHA256 || plan.DetailedResourceEvidenceSetSHA256 != detailedResourceEvidenceSetIdentity(detailed) {
		t.Fatalf("master strict path did not bind pressure evidence: %#v", plan)
	}
	if !plan.ProposalOnly || plan.RealRuntimeQualificationClaimed || plan.SyntheticCapacityQualificationClaimed || plan.RuntimeSupervisorIntegrationAuthorized {
		t.Fatalf("master strict path opened a runtime or production boundary: %#v", plan)
	}
}

func TestMasterStrictExpansionRejectsMissingDetailedEvidence(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	pressure := testHardwarePressureEvidence(request)

	_, err := PlanExpansionDeltaMasterStrict(ontology, foundation, baseline, catalog, adaptive, resources, nil, pressure, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "detailed resource evidence coverage mismatch") {
		t.Fatalf("expected missing detailed evidence rejection, got %v", err)
	}
}

func TestMasterStrictExpansionRejectsRuntimeQualificationClaim(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	pressure.RealRuntimeQualificationClaimed = true
	pressure.PressureSHA256 = hardwarePressureIdentity(pressure)

	_, err := PlanExpansionDeltaMasterStrict(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "unauthorized qualification boundary") {
		t.Fatalf("expected runtime qualification claim rejection, got %v", err)
	}
}
