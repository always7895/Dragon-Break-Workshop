package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func TestDevelopmentPlanningBundleAcceptsExactValidatedChain(t *testing.T) {
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}

	bundle, err := BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err != nil {
		t.Fatalf("BuildEvent142DevelopmentPlanningBundle: %v", err)
	}
	if bundle.SchemaVersion != DevelopmentPlanningBundleSchemaVersion {
		t.Fatalf("unexpected bundle schema: %q", bundle.SchemaVersion)
	}
	if bundle.PressureBoundExpansionPlanSHA256 != pressurePlan.PlanSHA256 || bundle.ExpansionPlanSHA256 != pressurePlan.ExpansionPlan.PlanSHA256 {
		t.Fatalf("pressure/expansion binding drift: %#v", bundle)
	}
	if bundle.HardwarePressureSHA256 != pressurePlan.HardwarePressureSHA256 || bundle.DetailedResourceEvidenceSetSHA256 != pressurePlan.DetailedResourceEvidenceSetSHA256 {
		t.Fatalf("pressure evidence binding drift: %#v", bundle)
	}
	if bundle.CanaryRollbackCleanupProposalSHA256 != canaryProposal.ProposalSHA256 || bundle.CanaryReviewBundleSHA256 != canaryProposal.CanaryReviewBundleSHA256 {
		t.Fatalf("canary binding drift: %#v", bundle)
	}
	if !bundle.CandidateCoverageComplete || !bundle.PressureEvidenceBound || !bundle.CanaryReviewBundleRevalidated || !bundle.CanaryRollbackCleanupBound || !bundle.RuntimeEvidenceRequired || bundle.RuntimeEvidenceCollected {
		t.Fatalf("development bundle evidence boundary drift: %#v", bundle)
	}
	if !bundle.ProposalOnly || bundle.GameOrMO2ReadAuthorized || bundle.FilesystemWriteAuthorized || bundle.ProviderCallsAuthorized || bundle.NetworkCallsAuthorized || bundle.RuntimeActionAuthorized || bundle.FormalProfileWriteAuthorized || bundle.ModActivationAuthorized || bundle.LOOTExecutionAuthorized || bundle.LoadOrderApplyAuthorized || bundle.AutomaticReplacementAuthorized || bundle.AutomaticDeletionAuthorized || bundle.RuntimeSupervisorIntegrationAuthorized || bundle.ProductionScopeIncluded {
		t.Fatalf("development bundle opened runtime/production authority: %#v", bundle)
	}
	if len(bundle.Candidates) != len(pressurePlan.ExpansionPlan.Added) {
		t.Fatalf("candidate coverage drift: %#v", bundle.Candidates)
	}
	if !validUpperSHA256(bundle.BundleSHA256) || bundle.BundleSHA256 != developmentPlanningBundleIdentity(bundle) {
		t.Fatalf("bundle identity drift: %q", bundle.BundleSHA256)
	}
}

func TestDevelopmentPlanningBundleRejectsPressurePlanIdentityDrift(t *testing.T) {
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	pressurePlan.PlanSHA256 = strings.Repeat("A", 64)

	_, err = BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "identity drift") {
		t.Fatalf("expected pressure-plan identity drift rejection, got %v", err)
	}
}

func TestDevelopmentPlanningBundleRejectsCanaryPressureBindingDrift(t *testing.T) {
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	canaryProposal.PressureBoundExpansionPlanSHA256 = strings.Repeat("A", 64)
	canaryProposal.ProposalSHA256 = canaryProposalIdentity(canaryProposal)

	_, err = BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "binding drift") {
		t.Fatalf("expected exact pressure-to-canary binding rejection, got %v", err)
	}
}

func TestDevelopmentPlanningBundleRejectsCanaryReviewBundleDrift(t *testing.T) {
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	reviewBundle.RuntimeActionPerformed = true
	reviewBundle.BundleSHA256 = canaryReviewBundleIdentity(reviewBundle)

	_, err = BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "execution-neutral") {
		t.Fatalf("expected canary review bundle activity rejection, got %v", err)
	}
}

func TestDevelopmentPlanningBundleRejectsCanaryExecutionAuthority(t *testing.T) {
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	canaryProposal.ModActivationAuthorized = true
	canaryProposal.ProposalSHA256 = canaryProposalIdentity(canaryProposal)

	_, err = BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "unauthorized runtime or production boundary") {
		t.Fatalf("expected canary execution authority rejection, got %v", err)
	}
}

func TestDevelopmentPlanningBundleRejectsRuntimeEvidenceAlreadyCollected(t *testing.T) {
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	canaryProposal.RuntimeEvidenceCollected = true
	canaryProposal.ProposalSHA256 = canaryProposalIdentity(canaryProposal)

	_, err = BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "runtime evidence is outside") {
		t.Fatalf("expected collected runtime evidence rejection, got %v", err)
	}
}

func TestDevelopmentPlanningBundleRejectsCandidateIdentityDrift(t *testing.T) {
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	canaryProposal.Candidates[0].CandidateIdentitySHA256 = strings.Repeat("B", 64)
	canaryProposal.ProposalSHA256 = canaryProposalIdentity(canaryProposal)

	_, err = BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "identity drift") {
		t.Fatalf("expected candidate identity drift rejection, got %v", err)
	}
}

func TestDevelopmentPlanningBundleRejectsCanaryProposalIdentityDrift(t *testing.T) {
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	canaryProposal.ProposalSHA256 = strings.Repeat("C", 64)

	_, err = BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "proposal_sha256 identity drift") {
		t.Fatalf("expected canary proposal identity drift rejection, got %v", err)
	}
}

func TestDevelopmentPlanningBundleRejectsIncompleteRollbackCoverage(t *testing.T) {
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	canaryProposal.Candidates[0].Rollback = canaryProposal.Candidates[0].Rollback[:1]
	canaryProposal.ProposalSHA256 = canaryProposalIdentity(canaryProposal)

	_, err = BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "rollback coverage mismatch") {
		t.Fatalf("expected rollback coverage rejection, got %v", err)
	}
}

func TestDevelopmentPlanningBundleIsDeterministicAcrossCandidateOrder(t *testing.T) {
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	first, err := BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err != nil {
		t.Fatalf("first development bundle: %v", err)
	}

	for left, right := 0, len(canaryProposal.Candidates)-1; left < right; left, right = left+1, right-1 {
		canaryProposal.Candidates[left], canaryProposal.Candidates[right] = canaryProposal.Candidates[right], canaryProposal.Candidates[left]
	}
	canaryProposal.ProposalSHA256 = canaryProposalIdentity(canaryProposal)
	second, err := BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err != nil {
		t.Fatalf("second development bundle: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("candidate input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}
