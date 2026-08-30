package progressiveqa

import (
	"strings"
	"testing"
	"time"
)

func TestExactProgressiveLadderAdmitsDurablePASSReuse(t *testing.T) {
	req := validRequest(ModSetFreezeGlobal)
	decision := Evaluate(req)
	if !decision.Admitted || len(decision.ReusedLanes) != 4 || decision.NextRequired != "" {
		t.Fatalf("valid ladder rejected: %+v", decision)
	}
}

func TestIdentityDriftInvalidatesEveryLane(t *testing.T) {
	mutations := []func(*Identity){
		func(i *Identity) { i.SourceSHA256 = strings.Repeat("9", 64) },
		func(i *Identity) { i.ToolSHA256 = strings.Repeat("9", 64) },
		func(i *Identity) { i.RuntimeSHA256 = strings.Repeat("9", 64) },
		func(i *Identity) { i.ConfigSHA256 = strings.Repeat("9", 64) },
		func(i *Identity) { i.OutputSHA256 = strings.Repeat("9", 64) },
	}
	for _, mutate := range mutations {
		req := validRequest(ModSetFreezeGlobal)
		mutate(&req.Evidence[3].Identity)
		if got := Evaluate(req); got.Admitted || got.NextRequired != ModSetFreezeGlobal {
			t.Fatalf("identity drift admitted: %+v", got)
		}
	}
}

func TestUnknownAutomationGapAndFailureNeverBecomePASS(t *testing.T) {
	for _, status := range []Status{RuntimeUnknown, AutomationGap, RuntimeFail, StaticPass} {
		req := validRequest(MilestoneSmoke)
		req.Evidence[2].Status = status
		if got := Evaluate(req); got.Admitted || got.NextRequired != MilestoneSmoke {
			t.Fatalf("status %s admitted: %+v", status, got)
		}
	}
}

func TestRuntimePASSRequiresAuthoritySignalsAndNonSyntheticEvidence(t *testing.T) {
	mutations := []func(*Evidence){
		func(e *Evidence) { e.RuntimeAuthorized = false },
		func(e *Evidence) { e.IndependentRuntimeSignals = 1 },
		func(e *Evidence) { e.RuntimeSignals = nil },
		func(e *Evidence) { e.RuntimeSignals[1].SourceSHA256 = e.RuntimeSignals[0].SourceSHA256 },
		func(e *Evidence) { e.RuntimeSignals[1].EvidenceSHA256 = e.RuntimeSignals[0].EvidenceSHA256 },
		func(e *Evidence) { e.RuntimeSignals[0].EvidenceSHA256 = "invalid" },
		func(e *Evidence) { e.SyntheticOnly = true },
	}
	for _, mutate := range mutations {
		req := validRequest(MilestoneSmoke)
		mutate(&req.Evidence[2])
		if got := Evaluate(req); got.Admitted {
			t.Fatalf("unqualified runtime evidence admitted: %+v", got)
		}
	}
}

func TestReuseExpiryAndFutureDatingFailClosed(t *testing.T) {
	cases := []func(*Request){
		func(r *Request) { r.Evidence[0].ReusableUntil = r.EvaluationAt },
		func(r *Request) { r.Evidence[0].CompletedAt = r.EvaluationAt.Add(time.Second) },
		func(r *Request) { r.Evidence[0].ReusableUntil = r.Evidence[0].CompletedAt },
		func(r *Request) { r.EvaluationAt = time.Time{} },
	}
	for _, mutate := range cases {
		req := validRequest(PerModStatic)
		mutate(&req)
		if got := Evaluate(req); got.Admitted {
			t.Fatalf("invalid time evidence admitted: %+v", got)
		}
	}
}

func TestCoverageMustBeExactUniqueAndOrdered(t *testing.T) {
	cases := []func(*Request){
		func(r *Request) { r.Evidence = r.Evidence[:2] },
		func(r *Request) { r.Evidence = append(r.Evidence, r.Evidence[2]) },
		func(r *Request) { r.Evidence[1].Lane = PerModStatic },
		func(r *Request) { r.Evidence[0], r.Evidence[1] = r.Evidence[1], r.Evidence[0] },
	}
	for _, mutate := range cases {
		req := validRequest(MilestoneSmoke)
		mutate(&req)
		if got := Evaluate(req); got.Admitted {
			t.Fatalf("non-exact ladder admitted: %+v", got)
		}
	}
}

func TestMalformedCompleteIdentityFailsClosed(t *testing.T) {
	for _, malformed := range []string{"", "abc", strings.Repeat("g", 64), strings.Repeat("a", 63)} {
		req := validRequest(PerModStatic)
		req.CurrentIdentity.OutputSHA256 = malformed
		if got := Evaluate(req); got.Admitted {
			t.Fatalf("malformed identity %q admitted", malformed)
		}
	}
}

func validRequest(target Lane) Request {
	evaluation := time.Date(2026, 8, 30, 12, 0, 0, 0, time.UTC)
	identity := Identity{
		SourceSHA256: strings.Repeat("a", 64), ToolSHA256: strings.Repeat("b", 64),
		RuntimeSHA256: strings.Repeat("c", 64), ConfigSHA256: strings.Repeat("d", 64),
		OutputSHA256: strings.Repeat("e", 64),
	}
	records := make([]Evidence, 0, 4)
	for i, lane := range lanes {
		record := Evidence{
			Lane: lane, Status: StaticPass, Identity: identity,
			CompletedAt:   evaluation.Add(-time.Duration(i+1) * time.Hour),
			ReusableUntil: evaluation.Add(24 * time.Hour), SyntheticOnly: true,
		}
		if i >= 2 {
			record.Status = AutomatedRuntimePass
			record.RuntimeAuthorized = true
			record.IndependentRuntimeSignals = 2
			record.RuntimeSignals = []RuntimeSignal{
				{SourceSHA256: strings.Repeat("1", 64), EvidenceSHA256: strings.Repeat("3", 64)},
				{SourceSHA256: strings.Repeat("2", 64), EvidenceSHA256: strings.Repeat("4", 64)},
			}
			record.SyntheticOnly = false
		}
		records = append(records, record)
	}
	return Request{TargetLane: target, EvaluationAt: evaluation, CurrentIdentity: identity, Evidence: records[:laneIndex(target)+1]}
}
