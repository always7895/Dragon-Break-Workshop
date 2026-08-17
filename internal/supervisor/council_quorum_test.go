package supervisor

import "testing"

func TestRequiredAdvisoryQuorumDoesNotSilentlyUseNoAIFallback(t *testing.T) {
	result := AgentCouncilResult{DeterministicCorePresent: true, DeterministicDisposition: CouncilPass}
	spec := AgentCouncilSpec{Mode: "LOCAL_ONLY", QuorumPolicy: "DIVERSITY_AWARE_MAJORITY", RequireAdvisoryQuorum: true, MinimumAdvisoryReceipts: 1, MinimumAdvisoryAgreement: 1}
	finishCouncil(&result, spec)
	if result.Disposition != CouncilDefer || result.NoAIFallbackUsed || result.AgreementReached {
		t.Fatalf("required quorum was silently bypassed: %+v", result)
	}
}

func TestOptionalAdvisoryCouncilMayUseDeterministicFallback(t *testing.T) {
	result := AgentCouncilResult{DeterministicCorePresent: true, DeterministicDisposition: CouncilPass}
	spec := AgentCouncilSpec{Mode: "LOCAL_FIRST", QuorumPolicy: "DIVERSITY_AWARE_MAJORITY", RequireAdvisoryQuorum: false, MinimumAdvisoryReceipts: 1, MinimumAdvisoryAgreement: 1}
	finishCouncil(&result, spec)
	if result.Disposition != CouncilPass || !result.NoAIFallbackUsed || !result.AgreementReached {
		t.Fatalf("optional fallback did not pass: %+v", result)
	}
}

func TestDecisionRequiresExplicitAdvisoryQuorum(t *testing.T) {
	executor := StepResult{Passed: true}
	tests := []StepResult{{ID: "t", Passed: true}}
	council := AgentCouncilResult{AdvisoryQuorumRequired: true, Disposition: CouncilDefer, AgreementReached: false, Problems: []string{"missing receipt"}}
	review := ReviewResult{Disposition: ReviewPass, Passed: true}
	arb := ArbitrationPolicy{AllowedProviders: []string{"openai-codex-cli"}}
	decision := decide(executor, tests, council, review, true, nil, Policy{}, arb)
	if decision.Passed || decision.HardFailure || !decision.ExceptionArbitrationRequired || decision.DecisionClass != "PENDING_REQUIRED_ADVISORY_QUORUM" {
		t.Fatalf("unexpected decision: %+v", decision)
	}
}
