package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func TestEvaluationBoundCanaryProposalAcceptsExactOriginalEvaluationTime(t *testing.T) {
	plan, bundle, binding := testPressurePlanEvaluationBindingFixture(t)

	bound, err := BuildEvaluationBoundCanaryProposal(plan, binding, bundle)
	if err != nil {
		t.Fatalf("BuildEvaluationBoundCanaryProposal: %v", err)
	}
	if bound.SchemaVersion != EvaluationBoundCanaryProposalSchemaVersion || bound.EvaluationUnix != testEvaluationUnix || !bound.EvaluationTimeContinuityComplete || !bound.ProposalOnly {
		t.Fatalf("unexpected evaluation-bound proposal: %#v", bound)
	}
	if bound.RuntimeActionAuthorized || bound.GameOrMO2AccessAuthorized || bound.FilesystemMutationAuthorized || bound.CapacityConsumptionAuthorized {
		t.Fatalf("evaluation binding widened authority: %#v", bound)
	}
	if !validUpperSHA256(bound.BoundProposalSHA256) || bound.BoundProposalSHA256 != evaluationBoundCanaryProposalIdentity(bound) {
		t.Fatalf("bound proposal identity drift: %q", bound.BoundProposalSHA256)
	}
}

func TestEvaluationBoundCanaryProposalRejectsRehashedShiftedCanaryEvaluationTime(t *testing.T) {
	plan, bundle, binding := testPressurePlanEvaluationBindingFixture(t)
	bundle.EvaluationUnix++
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildEvaluationBoundCanaryProposal(plan, binding, bundle)
	if err == nil || !strings.Contains(err.Error(), "original pressure-plan request evaluation time") {
		t.Fatalf("expected shifted evaluation-time rejection, got %v", err)
	}
}

func TestEvaluationBoundCanaryProposalRejectsRehashedBindingEvaluationTimeDrift(t *testing.T) {
	plan, bundle, binding := testPressurePlanEvaluationBindingFixture(t)
	binding.Request.EvaluationUnix++
	binding.EvaluationUnix++
	binding.BindingSHA256 = pressurePlanEvaluationBindingIdentity(binding)
	bundle.EvaluationUnix = binding.EvaluationUnix
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildEvaluationBoundCanaryProposal(plan, binding, bundle)
	if err == nil || !strings.Contains(err.Error(), "canonical semantic input payload drift") {
		t.Fatalf("expected semantic-input evaluation-time rejection, got %v", err)
	}
}

func TestEvaluationBoundCanaryProposalRejectsRehashedCandidateBindingDrift(t *testing.T) {
	plan, bundle, binding := testPressurePlanEvaluationBindingFixture(t)
	binding.CandidateBindings[0].Identity = strings.Repeat("A", 64)
	binding.BindingSHA256 = pressurePlanEvaluationBindingIdentity(binding)

	_, err := BuildEvaluationBoundCanaryProposal(plan, binding, bundle)
	if err == nil || !strings.Contains(err.Error(), "canonical semantic input payload drift") {
		t.Fatalf("expected candidate-binding rejection, got %v", err)
	}
}

func TestPressurePlanEvaluationBindingIsDeterministicAcrossInputOrder(t *testing.T) {
	plan, _, first := testPressurePlanEvaluationBindingFixture(t)
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	reverseCandidates(catalog.Candidates)
	reverseAdaptive(adaptive)
	reverseResources(resources)

	second, err := BuildPressurePlanEvaluationBinding(plan, ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err != nil {
		t.Fatalf("reordered binding: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("binding input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func TestPressurePlanEvaluationBindingRejectsAuthorityDrift(t *testing.T) {
	plan, bundle, binding := testPressurePlanEvaluationBindingFixture(t)
	binding.RuntimeActionAuthorized = true
	binding.BindingSHA256 = pressurePlanEvaluationBindingIdentity(binding)

	_, err := BuildEvaluationBoundCanaryProposal(plan, binding, bundle)
	if err == nil || !strings.Contains(err.Error(), "unauthorized execution or capacity boundary") {
		t.Fatalf("expected authority rejection, got %v", err)
	}
}

func testPressurePlanEvaluationBindingFixture(t *testing.T) (PressureBoundExpansionPlan, CanaryReviewBundle, PressurePlanEvaluationBinding) {
	t.Helper()
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	plan, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("pressure-bound fixture: %v", err)
	}
	binding, err := BuildPressurePlanEvaluationBinding(plan, ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err != nil {
		t.Fatalf("evaluation binding fixture: %v", err)
	}
	_, bundle := testCanaryProposalFixture(t)
	if bundle.PressureBoundExpansionPlanSHA256 != plan.PlanSHA256 {
		t.Fatal("fixture pressure-plan identities drifted")
	}
	return plan, bundle, binding
}
