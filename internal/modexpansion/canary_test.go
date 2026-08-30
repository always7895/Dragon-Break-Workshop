package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func TestCanaryRollbackCleanupProposalAcceptsCompleteExactEvidence(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)

	proposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err != nil {
		t.Fatalf("BuildCanaryRollbackCleanupProposal: %v", err)
	}
	if proposal.SchemaVersion != CanaryRollbackCleanupProposalSchemaVersion || len(proposal.Candidates) != len(pressurePlan.ExpansionPlan.Added) {
		t.Fatalf("unexpected proposal shape: %#v", proposal)
	}
	if !proposal.CandidateCoverageComplete || !proposal.RollbackCoverageComplete || !proposal.CleanupCoverageComplete || !proposal.RuntimeEvidenceRequired || proposal.RuntimeEvidenceCollected {
		t.Fatalf("coverage/evidence boundary drift: %#v", proposal)
	}
	if !proposal.ProposalOnly || proposal.RuntimeActionAuthorized || proposal.FilesystemWriteAuthorized || proposal.FormalProfileWriteAuthorized || proposal.ModActivationAuthorized || proposal.LOOTExecutionAuthorized || proposal.LoadOrderApplyAuthorized || proposal.AutomaticReplacementAuthorized || proposal.AutomaticDeletionAuthorized || proposal.RuntimeSupervisorIntegrationAuthorized {
		t.Fatalf("proposal opened runtime/production authority: %#v", proposal)
	}
	if proposal.PressureBoundExpansionPlanSHA256 != pressurePlan.PlanSHA256 || proposal.CanaryReviewBundleSHA256 != bundle.BundleSHA256 {
		t.Fatalf("upstream evidence bindings were not preserved: %#v", proposal)
	}
	if !validUpperSHA256(proposal.ProposalSHA256) || proposal.ProposalSHA256 != canaryProposalIdentity(proposal) {
		t.Fatalf("proposal identity drift: %q", proposal.ProposalSHA256)
	}
}

func TestCanaryRollbackCleanupProposalRejectsMissingCandidateReview(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	bundle.Candidates = bundle.Candidates[:len(bundle.Candidates)-1]
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "candidate review coverage mismatch") {
		t.Fatalf("expected missing candidate review rejection, got %v", err)
	}
}

func TestCanaryRollbackCleanupProposalRejectsCandidateIdentityDrift(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	bundle.Candidates[0].CandidateIdentitySHA256 = strings.Repeat("A", 64)
	bundle.Candidates[0].ReviewSHA256 = canaryCandidateReviewIdentity(bundle.Candidates[0])
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "identity drift") {
		t.Fatalf("expected candidate identity drift rejection, got %v", err)
	}
}

func TestCanaryRollbackCleanupProposalRejectsIncompleteRollbackCoverage(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	bundle.Candidates[0].Rollback = bundle.Candidates[0].Rollback[:1]
	bundle.Candidates[0].ReviewSHA256 = canaryCandidateReviewIdentity(bundle.Candidates[0])
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "rollback coverage mismatch") {
		t.Fatalf("expected rollback coverage rejection, got %v", err)
	}
}

func TestCanaryRollbackCleanupProposalRejectsRollbackStrategyDrift(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	bundle.Candidates[0].Rollback[0].Strategy = CanaryRollbackDiscardTemporaryState
	bundle.Candidates[0].ReviewSHA256 = canaryCandidateReviewIdentity(bundle.Candidates[0])
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "rollback strategy mismatch") {
		t.Fatalf("expected rollback strategy rejection, got %v", err)
	}
}

func TestCanaryRollbackCleanupProposalRejectsIncompleteCleanupCoverage(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	bundle.Candidates[0].Cleanup = bundle.Candidates[0].Cleanup[:1]
	bundle.Candidates[0].ReviewSHA256 = canaryCandidateReviewIdentity(bundle.Candidates[0])
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "cleanup coverage mismatch") {
		t.Fatalf("expected cleanup coverage rejection, got %v", err)
	}
}

func TestCanaryRollbackCleanupProposalRejectsUnknownEffectKind(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	bundle.Candidates[0].Effects[0].EffectKind = "unknown_effect"
	bundle.Candidates[0].ReviewSHA256 = canaryCandidateReviewIdentity(bundle.Candidates[0])
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "unsupported effect_kind") {
		t.Fatalf("expected unknown effect rejection, got %v", err)
	}
}

func TestCanaryRollbackCleanupProposalRejectsMissingRequiredObservation(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	bundle.Candidates[0].ObservationRequirements = []string{
		"critical_error_scan",
		"resource_pressure_observation",
		"rollback_recovery_check",
		"save_load_smoke",
		"script_health_check",
	}
	bundle.Candidates[0].ReviewSHA256 = canaryCandidateReviewIdentity(bundle.Candidates[0])
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "missing required observation") {
		t.Fatalf("expected missing observation rejection, got %v", err)
	}
}

func TestCanaryRollbackCleanupProposalRejectsStaleReviewEvidence(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	bundle.Candidates[0].ObservedUnix = 1
	bundle.Candidates[0].TTLSeconds = 10
	bundle.Candidates[0].ReviewSHA256 = canaryCandidateReviewIdentity(bundle.Candidates[0])
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "stale") {
		t.Fatalf("expected stale review evidence rejection, got %v", err)
	}
}

func TestCanaryRollbackCleanupProposalRejectsPerformedRuntimeOrMutationActivity(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	bundle.RuntimeActionPerformed = true
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "execution-neutral") {
		t.Fatalf("expected performed runtime activity rejection, got %v", err)
	}
}

func TestCanaryRollbackCleanupProposalRejectsUpstreamExecutionAuthorityDrift(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	pressurePlan.ExpansionPlan.ModActivationAuthorized = true
	pressurePlan.ExpansionPlan.PlanSHA256 = expansionPlanIdentity(pressurePlan.ExpansionPlan)
	pressurePlan.PlanSHA256 = pressureBoundExpansionPlanIdentity(pressurePlan)
	bundle.PressureBoundExpansionPlanSHA256 = pressurePlan.PlanSHA256
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "unauthorized execution boundary") {
		t.Fatalf("expected upstream authority drift rejection, got %v", err)
	}
}

func TestPressurePlanForCanaryRejectsEmbeddedPlanIdentityDrift(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	pressurePlan.ExpansionPlan.SemanticInputSHA256 = strings.Repeat("A", 64)
	pressurePlan.PlanSHA256 = pressureBoundExpansionPlanIdentity(pressurePlan)
	bundle.PressureBoundExpansionPlanSHA256 = pressurePlan.PlanSHA256
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "embedded expansion plan identity drift") {
		t.Fatalf("expected embedded-plan identity rejection, got %v", err)
	}
}

func TestPressurePlanForCanaryRejectsIncompleteSolverEvidence(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	pressurePlan.ExpansionPlan.Solver = nil
	pressurePlan.ExpansionPlan.PlanSHA256 = expansionPlanIdentity(pressurePlan.ExpansionPlan)
	pressurePlan.PlanSHA256 = pressureBoundExpansionPlanIdentity(pressurePlan)
	bundle.PressureBoundExpansionPlanSHA256 = pressurePlan.PlanSHA256
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "solver evidence is missing") {
		t.Fatalf("expected missing solver-evidence rejection, got %v", err)
	}
}

func TestPressurePlanForCanaryRejectsSolverBudgetExhaustion(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	pressurePlan.ExpansionPlan.Solver.BudgetExhausted = true
	pressurePlan.ExpansionPlan.Solver.SearchCompleted = false
	pressurePlan.ExpansionPlan.Solver.FeasibleSolutionFound = false
	pressurePlan.ExpansionPlan.PlanSHA256 = expansionPlanIdentity(pressurePlan.ExpansionPlan)
	pressurePlan.PlanSHA256 = pressureBoundExpansionPlanIdentity(pressurePlan)
	bundle.PressureBoundExpansionPlanSHA256 = pressurePlan.PlanSHA256
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "solver did not complete with a feasible bounded result") {
		t.Fatalf("expected exhausted-solver rejection, got %v", err)
	}
}

func TestPressurePlanForCanaryRejectsSolverSchemaOrAlgorithmDrift(t *testing.T) {
	for _, mutate := range []func(*ExpansionSolverEvidence){
		func(solver *ExpansionSolverEvidence) { solver.SchemaVersion = "unknown" },
		func(solver *ExpansionSolverEvidence) { solver.Algorithm = "unknown" },
	} {
		pressurePlan, bundle := testCanaryProposalFixture(t)
		mutate(pressurePlan.ExpansionPlan.Solver)
		rebindPressurePlanForCanaryTest(&pressurePlan, &bundle)

		_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
		if err == nil || !strings.Contains(err.Error(), "solver schema or algorithm drift") {
			t.Fatalf("expected solver schema/algorithm rejection, got %v", err)
		}
	}
}

func TestPressurePlanForCanaryRejectsSolverUsageOutsideBudget(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	pressurePlan.ExpansionPlan.Solver.EvaluationsUsed = pressurePlan.ExpansionPlan.Solver.EvaluationBudget + 1
	rebindPressurePlanForCanaryTest(&pressurePlan, &bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "usage is outside its bounded budget") {
		t.Fatalf("expected solver usage rejection, got %v", err)
	}
}

func TestPressurePlanForCanaryRejectsIncompleteCandidateAccounting(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	pressurePlan.ExpansionPlan.Solver.CompleteCandidateAccounting = false
	rebindPressurePlanForCanaryTest(&pressurePlan, &bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "candidate accounting is incomplete") {
		t.Fatalf("expected candidate-accounting rejection, got %v", err)
	}
}

func TestPressurePlanForCanaryRejectsSolverQualificationClaims(t *testing.T) {
	for _, mutate := range []func(*ExpansionSolverEvidence){
		func(solver *ExpansionSolverEvidence) { solver.GlobalOptimalityClaimed = true },
		func(solver *ExpansionSolverEvidence) { solver.RealRuntimeQualificationClaimed = true },
		func(solver *ExpansionSolverEvidence) { solver.SyntheticCapacityQualificationClaimed = true },
	} {
		pressurePlan, bundle := testCanaryProposalFixture(t)
		mutate(pressurePlan.ExpansionPlan.Solver)
		rebindPressurePlanForCanaryTest(&pressurePlan, &bundle)

		_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
		if err == nil || !strings.Contains(err.Error(), "unproven optimization or qualification boundary") {
			t.Fatalf("expected solver qualification rejection, got %v", err)
		}
	}
}

func rebindPressurePlanForCanaryTest(pressurePlan *PressureBoundExpansionPlan, bundle *CanaryReviewBundle) {
	pressurePlan.ExpansionPlan.PlanSHA256 = expansionPlanIdentity(pressurePlan.ExpansionPlan)
	pressurePlan.PlanSHA256 = pressureBoundExpansionPlanIdentity(*pressurePlan)
	bundle.PressureBoundExpansionPlanSHA256 = pressurePlan.PlanSHA256
	bundle.BundleSHA256 = canaryReviewBundleIdentity(*bundle)
}

func TestCanaryRollbackCleanupProposalIsDeterministicAcrossReviewOrder(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	first, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err != nil {
		t.Fatalf("first proposal: %v", err)
	}

	for left, right := 0, len(bundle.Candidates)-1; left < right; left, right = left+1, right-1 {
		bundle.Candidates[left], bundle.Candidates[right] = bundle.Candidates[right], bundle.Candidates[left]
	}
	for index := range bundle.Candidates {
		review := &bundle.Candidates[index]
		for left, right := 0, len(review.Effects)-1; left < right; left, right = left+1, right-1 {
			review.Effects[left], review.Effects[right] = review.Effects[right], review.Effects[left]
			review.Rollback[left], review.Rollback[right] = review.Rollback[right], review.Rollback[left]
			review.Cleanup[left], review.Cleanup[right] = review.Cleanup[right], review.Cleanup[left]
		}
		for left, right := 0, len(review.ObservationRequirements)-1; left < right; left, right = left+1, right-1 {
			review.ObservationRequirements[left], review.ObservationRequirements[right] = review.ObservationRequirements[right], review.ObservationRequirements[left]
		}
	}
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)
	second, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err != nil {
		t.Fatalf("second proposal: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("review input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func TestCanaryRollbackCleanupProposalRejectsReviewIdentityDrift(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	bundle.Candidates[0].ReviewSHA256 = strings.Repeat("F", 64)
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)

	_, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err == nil || !strings.Contains(err.Error(), "review_sha256 identity drift") {
		t.Fatalf("expected review identity drift rejection, got %v", err)
	}
}

func testCanaryProposalFixture(t *testing.T) (PressureBoundExpansionPlan, CanaryReviewBundle) {
	t.Helper()
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	detailed := testDetailedResourceEvidence(resources)
	pressure := testHardwarePressureEvidence(request)
	pressurePlan, err := PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
	if err != nil {
		t.Fatalf("pressure-bound fixture: %v", err)
	}

	bundle := CanaryReviewBundle{
		SchemaVersion:                    CanaryReviewBundleSchemaVersion,
		PressureBoundExpansionPlanSHA256: pressurePlan.PlanSHA256,
		EvaluationUnix:                   testEvaluationUnix,
	}
	for index, added := range pressurePlan.ExpansionPlan.Added {
		payloadID := added.CandidateID + ".payload"
		temporaryID := added.CandidateID + ".temporary"
		review := CanaryCandidateReview{
			CandidateID:             added.CandidateID,
			CandidateIdentitySHA256: added.CandidateIdentitySHA256,
			Effects: []CanaryEffect{
				{EffectID: payloadID, EffectKind: CanaryEffectCandidatePayload, EffectSHA256: repeatedCanarySHA(index, 1)},
				{EffectID: temporaryID, EffectKind: CanaryEffectTemporaryState, EffectSHA256: repeatedCanarySHA(index, 2)},
			},
			Rollback: []CanaryDisposition{
				{EffectID: payloadID, Strategy: CanaryRollbackRemoveCandidateDelta, EvidenceSHA256: repeatedCanarySHA(index, 3)},
				{EffectID: temporaryID, Strategy: CanaryRollbackDiscardTemporaryState, EvidenceSHA256: repeatedCanarySHA(index, 4)},
			},
			Cleanup: []CanaryDisposition{
				{EffectID: payloadID, Strategy: CanaryCleanupVerifyCandidateDeltaAbsent, EvidenceSHA256: repeatedCanarySHA(index, 5)},
				{EffectID: temporaryID, Strategy: CanaryCleanupVerifyTemporaryStateAbsent, EvidenceSHA256: repeatedCanarySHA(index, 6)},
			},
			ObservationRequirements: append([]string(nil), requiredCanaryObservationRequirements...),
			ProviderTrustState:      "trusted_primary",
			ObservedUnix:            900,
			TTLSeconds:              500,
			ReviewEvidenceSHA256:    repeatedCanarySHA(index, 7),
			Reviewed:                true,
		}
		review.ReviewSHA256 = canaryCandidateReviewIdentity(review)
		bundle.Candidates = append(bundle.Candidates, review)
	}
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)
	return pressurePlan, bundle
}

func repeatedCanarySHA(candidateIndex, salt int) string {
	alphabet := "123456789ABCDEF"
	char := alphabet[(candidateIndex+salt)%len(alphabet)]
	return strings.Repeat(string(char), 64)
}
