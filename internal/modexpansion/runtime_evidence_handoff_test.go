package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func testRuntimeEvidenceHandoffFixture(t *testing.T) (DevelopmentPlanningBundle, CanaryRollbackCleanupProposal) {
	t.Helper()
	pressurePlan, reviewBundle := testCanaryProposalFixture(t)
	canaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, reviewBundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	bundle, err := BuildEvent142DevelopmentPlanningBundle(pressurePlan, reviewBundle, canaryProposal)
	if err != nil {
		t.Fatalf("BuildEvent142DevelopmentPlanningBundle: %v", err)
	}
	return bundle, canaryProposal
}

func TestRuntimeEvidenceHandoffAcceptsExactValidatedDevelopmentBundle(t *testing.T) {
	bundle, canaryProposal := testRuntimeEvidenceHandoffFixture(t)
	handoff, err := BuildEvent142RuntimeEvidenceHandoff(bundle, canaryProposal)
	if err != nil {
		t.Fatalf("BuildEvent142RuntimeEvidenceHandoff: %v", err)
	}
	if handoff.SchemaVersion != RuntimeEvidenceHandoffSchemaVersion || handoff.ExpectedEvidencePacketSchemaVersion != FutureRuntimeEvidencePacketSchemaVersion {
		t.Fatalf("unexpected handoff schema: %#v", handoff)
	}
	if handoff.DevelopmentPlanningBundleSHA256 != bundle.BundleSHA256 || handoff.PressureBoundExpansionPlanSHA256 != bundle.PressureBoundExpansionPlanSHA256 || handoff.CanaryReviewBundleSHA256 != bundle.CanaryReviewBundleSHA256 || handoff.CanaryRollbackCleanupProposalSHA256 != bundle.CanaryRollbackCleanupProposalSHA256 {
		t.Fatalf("upstream handoff binding drift: %#v", handoff)
	}
	if !handoff.CandidateCoverageComplete || !handoff.ObservationCoverageComplete || !handoff.FutureLocalRuntimeEvidenceRequired || handoff.RuntimeEvidenceCollected || handoff.EvidenceCollectionAuthorized {
		t.Fatalf("future-evidence handoff boundary drift: %#v", handoff)
	}
	if !handoff.ProposalOnly || handoff.GameOrMO2ReadAuthorized || handoff.FilesystemWriteAuthorized || handoff.ProviderCallsAuthorized || handoff.NetworkCallsAuthorized || handoff.RuntimeActionAuthorized || handoff.FormalProfileWriteAuthorized || handoff.ModActivationAuthorized || handoff.LOOTExecutionAuthorized || handoff.LoadOrderApplyAuthorized || handoff.AutomaticReplacementAuthorized || handoff.AutomaticDeletionAuthorized || handoff.RuntimeSupervisorIntegrationAuthorized || handoff.ProductionScopeIncluded {
		t.Fatalf("handoff opened runtime/production authority: %#v", handoff)
	}
	if len(handoff.Candidates) != len(bundle.Candidates) {
		t.Fatalf("candidate coverage drift: %#v", handoff.Candidates)
	}
	for _, candidate := range handoff.Candidates {
		if err := validateObservationRequirements(candidate.ObservationRequirements); err != nil {
			t.Fatalf("candidate %q observation requirements: %v", candidate.CandidateID, err)
		}
	}
	if !validUpperSHA256(handoff.HandoffSHA256) || handoff.HandoffSHA256 != runtimeEvidenceHandoffIdentity(handoff) {
		t.Fatalf("handoff identity drift: %q", handoff.HandoffSHA256)
	}
}

func TestRuntimeEvidenceHandoffRejectsDevelopmentBundleIdentityDrift(t *testing.T) {
	bundle, canaryProposal := testRuntimeEvidenceHandoffFixture(t)
	bundle.BundleSHA256 = strings.Repeat("A", 64)
	_, err := BuildEvent142RuntimeEvidenceHandoff(bundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "bundle_sha256 identity drift") {
		t.Fatalf("expected development-bundle identity rejection, got %v", err)
	}
}

func TestRuntimeEvidenceHandoffRejectsCollectedRuntimeEvidence(t *testing.T) {
	bundle, canaryProposal := testRuntimeEvidenceHandoffFixture(t)
	bundle.RuntimeEvidenceCollected = true
	bundle.BundleSHA256 = developmentPlanningBundleIdentity(bundle)
	_, err := BuildEvent142RuntimeEvidenceHandoff(bundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "runtime evidence already collected") {
		t.Fatalf("expected collected-runtime-evidence rejection, got %v", err)
	}
}

func TestRuntimeEvidenceHandoffRejectsCanaryIdentityDrift(t *testing.T) {
	bundle, canaryProposal := testRuntimeEvidenceHandoffFixture(t)
	canaryProposal.ProposalSHA256 = strings.Repeat("B", 64)
	_, err := BuildEvent142RuntimeEvidenceHandoff(bundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "proposal_sha256 identity drift") {
		t.Fatalf("expected canary identity rejection, got %v", err)
	}
}

func TestRuntimeEvidenceHandoffRejectsCanaryBindingDrift(t *testing.T) {
	bundle, canaryProposal := testRuntimeEvidenceHandoffFixture(t)
	canaryProposal.CanaryReviewBundleSHA256 = strings.Repeat("C", 64)
	canaryProposal.ProposalSHA256 = canaryProposalIdentity(canaryProposal)
	_, err := BuildEvent142RuntimeEvidenceHandoff(bundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "development-bundle to canary binding drift") {
		t.Fatalf("expected bundle-to-canary binding rejection, got %v", err)
	}
}

func TestRuntimeEvidenceHandoffRejectsCandidateReviewBindingDrift(t *testing.T) {
	bundle, canaryProposal := testRuntimeEvidenceHandoffFixture(t)
	canaryProposal.Candidates[0].ReviewSHA256 = strings.Repeat("D", 64)
	canaryProposal.ProposalSHA256 = canaryProposalIdentity(canaryProposal)
	bundle.CanaryRollbackCleanupProposalSHA256 = canaryProposal.ProposalSHA256
	bundle.BundleSHA256 = developmentPlanningBundleIdentity(bundle)
	_, err := BuildEvent142RuntimeEvidenceHandoff(bundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "identity or review binding drift") {
		t.Fatalf("expected candidate review-binding rejection, got %v", err)
	}
}

func TestRuntimeEvidenceHandoffRejectsExecutionAuthority(t *testing.T) {
	bundle, canaryProposal := testRuntimeEvidenceHandoffFixture(t)
	canaryProposal.RuntimeActionAuthorized = true
	canaryProposal.ProposalSHA256 = canaryProposalIdentity(canaryProposal)
	bundle.CanaryRollbackCleanupProposalSHA256 = canaryProposal.ProposalSHA256
	bundle.BundleSHA256 = developmentPlanningBundleIdentity(bundle)
	_, err := BuildEvent142RuntimeEvidenceHandoff(bundle, canaryProposal)
	if err == nil || !strings.Contains(err.Error(), "unauthorized runtime or production boundary") {
		t.Fatalf("expected execution-authority rejection, got %v", err)
	}
}

func TestRuntimeEvidenceHandoffIsDeterministicAcrossCandidateOrder(t *testing.T) {
	bundle, canaryProposal := testRuntimeEvidenceHandoffFixture(t)
	first, err := BuildEvent142RuntimeEvidenceHandoff(bundle, canaryProposal)
	if err != nil {
		t.Fatalf("first handoff: %v", err)
	}

	for left, right := 0, len(bundle.Candidates)-1; left < right; left, right = left+1, right-1 {
		bundle.Candidates[left], bundle.Candidates[right] = bundle.Candidates[right], bundle.Candidates[left]
	}
	bundle.BundleSHA256 = developmentPlanningBundleIdentity(bundle)
	for left, right := 0, len(canaryProposal.Candidates)-1; left < right; left, right = left+1, right-1 {
		canaryProposal.Candidates[left], canaryProposal.Candidates[right] = canaryProposal.Candidates[right], canaryProposal.Candidates[left]
	}
	canaryProposal.ProposalSHA256 = canaryProposalIdentity(canaryProposal)
	bundle.CanaryRollbackCleanupProposalSHA256 = canaryProposal.ProposalSHA256
	bundle.BundleSHA256 = developmentPlanningBundleIdentity(bundle)
	second, err := BuildEvent142RuntimeEvidenceHandoff(bundle, canaryProposal)
	if err != nil {
		t.Fatalf("second handoff: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("candidate input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}
