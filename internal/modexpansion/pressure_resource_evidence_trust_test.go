package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func TestPressureResourceEvidenceTrustRejectsHistoricalSelfAssertionsWithoutAttestations(t *testing.T) {
	plan, resources, detailed, pressure, policy := testPressureResourceEvidenceTrustInputs(t)
	if plan.SchemaVersion == "" {
		t.Fatal("historical pressure builder did not accept the self-asserted fixture")
	}
	_, err := BuildPressureResourceEvidenceTrustBinding(plan, resources, detailed, pressure, testEvaluationUnix, policy, nil)
	if err == nil || !strings.Contains(err.Error(), "coverage is not exact") {
		t.Fatalf("expected missing independent attestations to fail, got %v", err)
	}
}

func TestPressureResourceEvidenceTrustAcceptsExactIndependentCoverage(t *testing.T) {
	plan, resources, detailed, pressure, policy := testPressureResourceEvidenceTrustInputs(t)
	attestations := testPressureResourceEvidenceAttestations(t, resources, detailed, pressure, policy)
	binding, err := BuildPressureResourceEvidenceTrustBinding(plan, resources, detailed, pressure, testEvaluationUnix, policy, attestations)
	if err != nil {
		t.Fatalf("BuildPressureResourceEvidenceTrustBinding: %v", err)
	}
	if err := ValidatePressureResourceEvidenceTrustBinding(binding, plan, resources, detailed, pressure, testEvaluationUnix); err != nil {
		t.Fatalf("ValidatePressureResourceEvidenceTrustBinding: %v", err)
	}
	if binding.PressureBoundExpansionPlanSHA256 != plan.PlanSHA256 || binding.ExpansionSemanticInputSHA256 != plan.ExpansionPlan.SemanticInputSHA256 ||
		binding.DetailedResourceEvidenceSetSHA256 != plan.DetailedResourceEvidenceSetSHA256 || binding.HardwarePressureSHA256 != pressure.PressureSHA256 {
		t.Fatalf("pressure trust binding identity drifted: %#v", binding)
	}
	if len(binding.Attestations) != len(resources)*3+3 {
		t.Fatalf("attestation coverage = %d, want %d", len(binding.Attestations), len(resources)*3+3)
	}
	if !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized ||
		binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized {
		t.Fatalf("pressure trust binding widened authority: %#v", binding)
	}
	if binding.BindingSHA256 != pressureResourceEvidenceTrustBindingIdentity(binding) {
		t.Fatal("binding identity drifted")
	}
}

func TestPressureResourceEvidenceTrustRejectsRehashedCallerCapacityClaims(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	originalPlan, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("original pressure plan: %v", err)
	}
	policy := testPressureResourceEvidenceTrustPolicy(t)
	attestations := testPressureResourceEvidenceAttestations(t, resources, detailed, pressure, policy)
	binding, err := BuildPressureResourceEvidenceTrustBinding(originalPlan, resources, detailed, pressure, request.EvaluationUnix, policy, attestations)
	if err != nil {
		t.Fatalf("original pressure trust binding: %v", err)
	}

	pressure.PhysicalMemoryBytes++
	pressure.HardwareProfileSHA256 = strings.Repeat("9", 64)
	pressure.EvidenceSHA256 = strings.Repeat("8", 64)
	pressure.PressureSHA256 = hardwarePressureIdentity(pressure)
	changedPlan, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("historical builder unexpectedly rejected rehashed caller capacity: %v", err)
	}
	if changedPlan.PlanSHA256 == originalPlan.PlanSHA256 {
		t.Fatal("rehashed capacity fixture did not change plan identity")
	}
	if err := ValidatePressureResourceEvidenceTrustBinding(binding, changedPlan, resources, detailed, pressure, request.EvaluationUnix); err == nil {
		t.Fatal("original independent trust binding admitted rehashed caller capacity")
	}
}

func TestPressureResourceEvidenceTrustRejectsRehashedAggregateAndDetailClaims(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	originalPlan, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("original pressure plan: %v", err)
	}
	policy := testPressureResourceEvidenceTrustPolicy(t)
	binding, err := BuildPressureResourceEvidenceTrustBinding(originalPlan, resources, detailed, pressure, request.EvaluationUnix, policy, testPressureResourceEvidenceAttestations(t, resources, detailed, pressure, policy))
	if err != nil {
		t.Fatalf("original pressure trust binding: %v", err)
	}

	resources[2].EvidenceSHA256 = strings.Repeat("9", 64)
	detailed[2].AggregateEvidenceSHA256 = resources[2].EvidenceSHA256
	detailed[2].ReviewEvidenceSHA256 = strings.Repeat("8", 64)
	detailed[2].DetailSHA256 = detailedResourceEvidenceIdentity(detailed[2])
	changedPlan, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("historical builder unexpectedly rejected rehashed resource claims: %v", err)
	}
	if err := ValidatePressureResourceEvidenceTrustBinding(binding, changedPlan, resources, detailed, pressure, request.EvaluationUnix); err == nil {
		t.Fatal("original independent trust binding admitted rehashed resource claims")
	}
}

func TestPressureResourceEvidenceTrustIsDeterministicAcrossResourceOrder(t *testing.T) {
	plan, resources, detailed, pressure, policy := testPressureResourceEvidenceTrustInputs(t)
	first, err := BuildPressureResourceEvidenceTrustBinding(plan, resources, detailed, pressure, testEvaluationUnix, policy, testPressureResourceEvidenceAttestations(t, resources, detailed, pressure, policy))
	if err != nil {
		t.Fatal(err)
	}
	reverseResources(resources)
	for left, right := 0, len(detailed)-1; left < right; left, right = left+1, right-1 {
		detailed[left], detailed[right] = detailed[right], detailed[left]
	}
	secondAttestations := testPressureResourceEvidenceAttestations(t, resources, detailed, pressure, policy)
	second, err := BuildPressureResourceEvidenceTrustBinding(plan, resources, detailed, pressure, testEvaluationUnix, policy, secondAttestations)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("pressure resource trust order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func TestPressureResourceEvidenceTrustRejectsProducerReviewerOverlap(t *testing.T) {
	_, err := SealPressureResourceEvidenceTrustPolicy(PressureResourceEvidenceTrustPolicy{
		SchemaVersion:         PressureResourceEvidenceTrustPolicySchemaVersion,
		TrustRootSHA256:       strings.Repeat("1", 64),
		TrustedProducerSHA256: []string{strings.Repeat("2", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("2", 64)},
	})
	if err == nil || !strings.Contains(err.Error(), "must be independent") {
		t.Fatalf("expected producer/reviewer overlap rejection, got %v", err)
	}
}

func testPressureResourceEvidenceTrustInputs(t *testing.T) (PressureBoundExpansionPlan, []ResourceEvidence, []DetailedResourceEvidence, HardwarePressureEvidence, PressureResourceEvidenceTrustPolicy) {
	t.Helper()
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	plan, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("pressure-bound fixture: %v", err)
	}
	return plan, resources, detailed, pressure, testPressureResourceEvidenceTrustPolicy(t)
}

func testPressureResourceEvidenceTrustPolicy(t *testing.T) PressureResourceEvidenceTrustPolicy {
	t.Helper()
	policy, err := SealPressureResourceEvidenceTrustPolicy(PressureResourceEvidenceTrustPolicy{
		SchemaVersion:         PressureResourceEvidenceTrustPolicySchemaVersion,
		TrustRootSHA256:       strings.Repeat("1", 64),
		TrustedProducerSHA256: []string{strings.Repeat("2", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("3", 64)},
	})
	if err != nil {
		t.Fatalf("seal pressure resource trust policy: %v", err)
	}
	return policy
}

func testPressureResourceEvidenceAttestations(t *testing.T, resources []ResourceEvidence, detailed []DetailedResourceEvidence, pressure HardwarePressureEvidence, policy PressureResourceEvidenceTrustPolicy) []PressureResourceEvidenceAttestation {
	t.Helper()
	_, resourcesByID, err := validatePressureResourceAggregateSet(resources, testEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	subjects, err := pressureResourceEvidenceTrustSubjects(resourcesByID, detailed, pressure)
	if err != nil {
		t.Fatal(err)
	}
	result := make([]PressureResourceEvidenceAttestation, 0, len(subjects))
	for _, subject := range subjects {
		attestation, err := SealPressureResourceEvidenceAttestation(policy, PressureResourceEvidenceAttestation{
			SubjectType: subject.SubjectType, SubjectID: subject.SubjectID, ClaimSHA256: subject.ClaimSHA256,
			ProducerSHA256: strings.Repeat("2", 64), ReviewerSHA256: strings.Repeat("3", 64),
			CompletedUnix: subject.CompletedUnix, ReviewedUnix: subject.CompletedUnix + 10,
			ExpiresUnix: testEvaluationUnix + 1, IndependentReview: true,
		})
		if err != nil {
			t.Fatal(err)
		}
		if attestation.ExpiresUnix > subject.MaximumExpiry {
			t.Fatal("test attestation exceeds underlying TTL")
		}
		result = append(result, attestation)
	}
	return result
}
