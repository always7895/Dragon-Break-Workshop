package modexpansion

import (
	"math"
	"reflect"
	"strings"
	"testing"
)

func TestPressureBoundExpansionAcceptsCompleteConservativeEvidence(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)

	plan, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("PlanExpansionDeltaStrictWithPressure: %v", err)
	}
	if plan.SchemaVersion != PressureBoundExpansionPlanSchemaVersion || plan.ExpansionPlan.SchemaVersion != ExpansionPlanSchemaVersion {
		t.Fatalf("unexpected pressure-bound plan schema: %#v", plan)
	}
	if !plan.SceneResidencyModelComplete || !plan.ShaderCacheCostModelComplete || !plan.VisualProfileVRAMCostModelComplete || !plan.EvidenceComplete {
		t.Fatalf("detailed pressure model was not marked complete: %#v", plan)
	}
	if !plan.ProposalOnly || plan.RealRuntimeQualificationClaimed || plan.SyntheticCapacityQualificationClaimed || plan.RuntimeSupervisorIntegrationAuthorized {
		t.Fatalf("pressure model opened a runtime/production boundary: %#v", plan)
	}
	if plan.HardwarePressureSHA256 != pressure.PressureSHA256 || plan.DetailedResourceEvidenceSetSHA256 != detailedResourceEvidenceSetIdentity(detailed) {
		t.Fatalf("pressure/detail identities were not bound into wrapper: %#v", plan)
	}
	if !validUpperSHA256(plan.PlanSHA256) || plan.PlanSHA256 != pressureBoundExpansionPlanIdentity(plan) {
		t.Fatalf("invalid pressure-bound plan identity: %q", plan.PlanSHA256)
	}
}

func TestPressureBoundExpansionRejectsIncompleteDetailedEvidence(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	detailed[0].EvidenceComplete = false
	detailed[0].DetailSHA256 = detailedResourceEvidenceIdentity(detailed[0])
	pressure := testHardwarePressureEvidence(request)

	_, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "incomplete") {
		t.Fatalf("expected incomplete detailed evidence rejection, got %v", err)
	}
}

func TestPressureBoundExpansionRejectsUnknownResourceComponents(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	detailed[1].UnknownComponentsPresent = true
	detailed[1].DetailSHA256 = detailedResourceEvidenceIdentity(detailed[1])
	pressure := testHardwarePressureEvidence(request)

	_, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "unknown components") {
		t.Fatalf("expected unknown-component rejection, got %v", err)
	}
}

func TestPressureBoundExpansionRejectsDetailedAggregateDrift(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	detailed[2].SceneResidency.TextureBytes++
	detailed[2].DetailSHA256 = detailedResourceEvidenceIdentity(detailed[2])
	pressure := testHardwarePressureEvidence(request)

	_, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "do not match aggregate") {
		t.Fatalf("expected detailed aggregate drift rejection, got %v", err)
	}
}

func TestPressureBoundExpansionRejectsRequestBeyondHardwareEnvelope(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	request.VisualProfileVRAMBudgetBytes = pressure.VisualProfileVRAMBudgetBytes + 1

	_, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "exceeds conservative hardware-pressure envelope") {
		t.Fatalf("expected hardware-envelope rejection, got %v", err)
	}
}

func TestPressureBoundExpansionRejectsInsufficientHeadroom(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	pressure.RequiredVRAMHeadroomBytes = pressure.DedicatedVRAMBytes
	pressure.PressureSHA256 = hardwarePressureIdentity(pressure)

	_, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "visual VRAM pressure envelope exceeds capacity") {
		t.Fatalf("expected VRAM headroom rejection, got %v", err)
	}
}

func TestPressureBoundExpansionRejectsCapacityArithmeticOverflow(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	pressure.ReservedSystemMemoryBytes = math.MaxUint64
	pressure.RequiredSystemMemoryHeadroomBytes = 1
	pressure.PressureSHA256 = hardwarePressureIdentity(pressure)

	_, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "capacity arithmetic overflow") {
		t.Fatalf("expected overflow rejection, got %v", err)
	}
}

func TestPressureBoundExpansionRejectsStalePressureEvidence(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	pressure.ObservedUnix = 1
	pressure.TTLSeconds = 10
	pressure.PressureSHA256 = hardwarePressureIdentity(pressure)

	_, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "stale") {
		t.Fatalf("expected stale pressure evidence rejection, got %v", err)
	}
}

func TestPressureBoundExpansionRejectsRuntimeQualificationClaim(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	pressure.RealRuntimeQualificationClaimed = true
	pressure.PressureSHA256 = hardwarePressureIdentity(pressure)

	_, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "unauthorized qualification boundary") {
		t.Fatalf("expected runtime-qualification claim rejection, got %v", err)
	}
}

func TestPressureBoundExpansionIsDeterministicAcrossDetailedEvidenceOrder(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	first, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("first pressure-bound plan: %v", err)
	}

	for left, right := 0, len(detailed)-1; left < right; left, right = left+1, right-1 {
		detailed[left], detailed[right] = detailed[right], detailed[left]
	}
	second, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("second pressure-bound plan: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("detailed input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func testDetailedResourceEvidence(resources []ResourceEvidence) []DetailedResourceEvidence {
	result := make([]DetailedResourceEvidence, 0, len(resources))
	for _, resource := range resources {
		item := DetailedResourceEvidence{
			SchemaVersion:           DetailedResourceEvidenceSchemaVersion,
			CandidateID:             resource.CandidateID,
			AggregateEvidenceSHA256: resource.EvidenceSHA256,
			EvidenceMethod:          ResourceEvidenceMethodStaticReview,
			SceneResidency: SceneResidencyBreakdown{
				TextureBytes: resource.SceneResidencyBytes,
			},
			ShaderCache: ShaderCacheBreakdown{
				PipelineCacheBytes: resource.ShaderCacheBytes,
			},
			VisualVRAM: VisualVRAMBreakdown{
				TextureBytes: resource.VisualProfileVRAMBytes,
			},
			EvidenceComplete:     true,
			ProviderTrustState:   "trusted_primary",
			ObservedUnix:         900,
			TTLSeconds:           500,
			ReviewEvidenceSHA256: strings.Repeat("D", 64),
			Reviewed:             true,
		}
		item.DetailSHA256 = detailedResourceEvidenceIdentity(item)
		result = append(result, item)
	}
	return result
}

func testHardwarePressureEvidence(request ExpansionRequest) HardwarePressureEvidence {
	pressure := HardwarePressureEvidence{
		SchemaVersion:                     HardwarePressureEvidenceSchemaVersion,
		HardwareProfileSHA256:             strings.Repeat("E", 64),
		CapacityBasis:                     HardwarePressureBasisReadOnlyInventory,
		PhysicalMemoryBytes:               4096,
		ReservedSystemMemoryBytes:         512,
		RequiredSystemMemoryHeadroomBytes: 512,
		DedicatedVRAMBytes:                2048,
		ReservedVRAMBytes:                 256,
		RequiredVRAMHeadroomBytes:         256,
		ShaderCacheStorageCapacityBytes:   4096,
		ReservedShaderCacheStorageBytes:   512,
		RequiredShaderCacheHeadroomBytes:  512,
		SceneResidencyBudgetBytes:         request.SceneResidencyBudgetBytes,
		ShaderCacheBudgetBytes:            request.ShaderCacheBudgetBytes,
		VisualProfileVRAMBudgetBytes:      request.VisualProfileVRAMBudgetBytes,
		EvidenceComplete:                  true,
		InventoryReadOnly:                 true,
		ProviderTrustState:                "trusted_primary",
		ObservedUnix:                      900,
		TTLSeconds:                        500,
		EvidenceSHA256:                    strings.Repeat("F", 64),
		Reviewed:                          true,
		ProposalOnly:                      true,
	}
	pressure.PressureSHA256 = hardwarePressureIdentity(pressure)
	return pressure
}
