package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"
)

type event174ExecutionGateInputs struct {
	event173Inputs event173AuthorizationAdmissionInputs
	admissionRaw   []byte
	gateEvidenceRaw []byte
}

func event174ExecutionGateLogicOnlyFixture(t *testing.T) event174ExecutionGateInputs {
	t.Helper()
	in := event173AuthorizationAdmissionLogicOnlyFixture(t)
	admission, err := admitEvent173Authorization(in, in.requestRaw, in.evidenceRaw, 1_800_000_180)
	if err != nil {
		t.Fatalf("build Event173 admission logic fixture: %v", err)
	}
	admissionRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatalf("marshal Event173 admission logic fixture: %v", err)
	}
	var authorizationEvidence RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence
	if err := json.Unmarshal(in.evidenceRaw, &authorizationEvidence); err != nil {
		t.Fatalf("decode Event173 authorization evidence logic fixture: %v", err)
	}
	// This is a unit-test logic fixture only. It exercises the branch that would
	// accept independently produced runtime-owner/preflight/rollback/verification
	// evidence, but it is never stored or asserted as real runtime authority.
	gateEvidence := RuntimeOperationalExecutionGateEvidence{
		SchemaVersion:                       RuntimeOperationalExecutionGateEvidenceSchemaVersion,
		Event:                               RuntimeOperationalExecutionGateEventNumber,
		ParentEvent:                         RuntimeOperationalExecutionGateParentEvent,
		Event173AdmissionDocumentSHA256:     upperSHA256Bytes(admissionRaw),
		Event173AdmissionSHA256:             admission.AdmissionSHA256,
		AuthorizationEvidenceDocumentSHA256: admission.AuthorizationEvidenceDocumentSHA256,
		PlanningSubjectSHA256:               admission.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:  admission.AuthorizedOperationalCapacityBytes,
		GateInstanceID:                      "event174-gate-instance",
		RuntimeOwnerID:                      "event174-runtime-owner",
		DeterministicPreflightSHA256:        strings.Repeat("C", 64),
		RollbackPlanSHA256:                  strings.Repeat("D", 64),
		PostWriteVerificationPlanSHA256:     strings.Repeat("E", 64),
		ReplayGuardSHA256:                   strings.Repeat("F", 64),
		ExclusiveRuntimeOwnership:           true,
		NoConflictingRuntimeOwner:           true,
		DeterministicPreflightComplete:      true,
		RollbackPlanReady:                   true,
		PostWriteVerificationReady:          true,
		ReplayProtectionActive:              true,
		SupervisorSafetyInvariantsVerified:  true,
		DevelopmentEvidenceOnly:             true,
		PlanningOnly:                        true,
		Safety:                              SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	gateEvidence.EvidenceSHA256 = runtimeOperationalExecutionGateEvidenceIdentity(gateEvidence)
	gateEvidenceRaw, err := json.Marshal(gateEvidence)
	if err != nil {
		t.Fatalf("marshal Event174 execution gate logic fixture: %v", err)
	}
	if authorizationEvidence.ExpiresAtUnix < 1_800_000_181 {
		t.Fatal("Event173 authorization fixture does not cover Event174 gate time")
	}
	return event174ExecutionGateInputs{
		event173Inputs: in,
		admissionRaw:   admissionRaw,
		gateEvidenceRaw: gateEvidenceRaw,
	}
}

func evaluateEvent174ExecutionGate(in event174ExecutionGateInputs, admissionRaw, gateEvidenceRaw []byte, gateUnix int64) (RuntimeOperationalExecutionGateDecision, error) {
	return EvaluateRuntimeOperationalExecutionGate(
		in.event173Inputs.policyChangeRequestRaw,
		in.event173Inputs.reviewRaw,
		in.event173Inputs.decisionRaw,
		in.event173Inputs.requestRaw,
		in.event173Inputs.evidenceRaw,
		admissionRaw,
		gateEvidenceRaw,
		gateUnix,
	)
}

func TestEvaluateRuntimeOperationalExecutionGateRecordsOnlyBoundedDevelopmentPermitEligibility(t *testing.T) {
	in := event174ExecutionGateLogicOnlyFixture(t)
	got, err := evaluateEvent174ExecutionGate(in, in.admissionRaw, in.gateEvidenceRaw, 1_800_000_181)
	if err != nil {
		t.Fatalf("evaluate Event174 execution gate logic fixture: %v", err)
	}
	if got.SchemaVersion != RuntimeOperationalExecutionGateDecisionSchemaVersion || got.Event != 174 || got.ParentEvent != 173 || got.AuthorizedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event174 execution gate identity or accounting")
	}
	if got.Event173AdmissionDocumentSHA256 != upperSHA256Bytes(in.admissionRaw) || !got.ExactEvent173AdmissionReconstruction || !got.FreshExternalAuthorizationWindowOpenAtGate || !got.ExactBoundedCapacityBinding || !got.ExclusiveRuntimeOwnershipVerified || !got.DeterministicPreflightVerified || !got.RollbackReadinessVerified || !got.PostWriteVerificationReadinessVerified || !got.ReplaySafetyVerified || !got.SupervisorSafetyInvariantsVerified || !got.GatePrerequisitesSatisfied || !got.RuntimeOperationalExecutionPermitEligibleAsDevelopmentEvidence || !got.SeparateRuntimeInvokerStillRequired {
		t.Fatal("Event174 execution gate omitted required fail-closed evidence")
	}
	if got.DirectRuntimeOperationalExecutionAuthorizedByGate || got.RuntimeOperationalExecutionPerformedByGate || got.OperationalCapacityConsumedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event174 execution gate widened runtime authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.DecisionSHA256) || got.DecisionSHA256 != runtimeOperationalExecutionGateDecisionIdentity(got) {
		t.Fatal("Event174 execution gate development identity is invalid")
	}
}

func TestEvaluateRuntimeOperationalExecutionGateRejectsExpiredDriftedOrUnsafeEvidence(t *testing.T) {
	in := event174ExecutionGateLogicOnlyFixture(t)
	var gateEvidence RuntimeOperationalExecutionGateEvidence
	if err := json.Unmarshal(in.gateEvidenceRaw, &gateEvidence); err != nil {
		t.Fatal(err)
	}
	cases := []struct {
		name   string
		mutate func(*RuntimeOperationalExecutionGateEvidence)
		at     int64
	}{
		{name: "expired", mutate: func(*RuntimeOperationalExecutionGateEvidence) {}, at: 1_800_000_191},
		{name: "capacity-drift", mutate: func(v *RuntimeOperationalExecutionGateEvidence) { v.AuthorizedOperationalCapacityBytes++ }, at: 1_800_000_181},
		{name: "no-exclusive-owner", mutate: func(v *RuntimeOperationalExecutionGateEvidence) { v.ExclusiveRuntimeOwnership = false }, at: 1_800_000_181},
		{name: "conflicting-owner", mutate: func(v *RuntimeOperationalExecutionGateEvidence) { v.NoConflictingRuntimeOwner = false }, at: 1_800_000_181},
		{name: "missing-preflight", mutate: func(v *RuntimeOperationalExecutionGateEvidence) { v.DeterministicPreflightComplete = false }, at: 1_800_000_181},
		{name: "missing-rollback", mutate: func(v *RuntimeOperationalExecutionGateEvidence) { v.RollbackPlanReady = false }, at: 1_800_000_181},
		{name: "missing-post-write-verification", mutate: func(v *RuntimeOperationalExecutionGateEvidence) { v.PostWriteVerificationReady = false }, at: 1_800_000_181},
		{name: "missing-replay-protection", mutate: func(v *RuntimeOperationalExecutionGateEvidence) { v.ReplayProtectionActive = false }, at: 1_800_000_181},
		{name: "supervisor-invariants-unverified", mutate: func(v *RuntimeOperationalExecutionGateEvidence) { v.SupervisorSafetyInvariantsVerified = false }, at: 1_800_000_181},
		{name: "prior-execution", mutate: func(v *RuntimeOperationalExecutionGateEvidence) { v.PriorExecutionDetected = true }, at: 1_800_000_181},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := gateEvidence
			tc.mutate(&candidate)
			candidate.EvidenceSHA256 = runtimeOperationalExecutionGateEvidenceIdentity(candidate)
			raw, err := json.Marshal(candidate)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := evaluateEvent174ExecutionGate(in, in.admissionRaw, raw, tc.at); err == nil {
				t.Fatalf("accepted invalid Event174 execution gate case %s", tc.name)
			}
		})
	}
}

func TestEvaluateRuntimeOperationalExecutionGateRejectsForgedAdmissionUnknownFieldsAndReplayWidening(t *testing.T) {
	in := event174ExecutionGateLogicOnlyFixture(t)

	var admissionObject map[string]any
	if err := json.Unmarshal(in.admissionRaw, &admissionObject); err != nil {
		t.Fatal(err)
	}
	admissionObject["unexpected_field"] = true
	unknownAdmissionRaw, err := json.Marshal(admissionObject)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := evaluateEvent174ExecutionGate(in, unknownAdmissionRaw, in.gateEvidenceRaw, 1_800_000_181); err == nil {
		t.Fatal("accepted Event173 admission with unknown field")
	}

	var admission RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission
	if err := json.Unmarshal(in.admissionRaw, &admission); err != nil {
		t.Fatal(err)
	}
	admission.PlanningSubjectSHA256 = strings.Repeat("9", 64)
	admission.AdmissionSHA256 = runtimeOperationalExecutionFreshRuntimeUseAuthorizationAdmissionIdentity(admission)
	forgedAdmissionRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := evaluateEvent174ExecutionGate(in, forgedAdmissionRaw, in.gateEvidenceRaw, 1_800_000_181); err == nil {
		t.Fatal("accepted self-consistent Event173 admission that does not reconstruct from exact upstream evidence")
	}

	var gateObject map[string]any
	if err := json.Unmarshal(in.gateEvidenceRaw, &gateObject); err != nil {
		t.Fatal(err)
	}
	gateObject["unexpected_field"] = true
	unknownGateRaw, err := json.Marshal(gateObject)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := evaluateEvent174ExecutionGate(in, in.admissionRaw, unknownGateRaw, 1_800_000_181); err == nil {
		t.Fatal("accepted Event174 execution gate evidence with unknown field")
	}

	var gateEvidence RuntimeOperationalExecutionGateEvidence
	if err := json.Unmarshal(in.gateEvidenceRaw, &gateEvidence); err != nil {
		t.Fatal(err)
	}
	gateEvidence.DeterministicPreflightSHA256 = admission.AdmissionSHA256
	gateEvidence.EvidenceSHA256 = runtimeOperationalExecutionGateEvidenceIdentity(gateEvidence)
	reusedRaw, err := json.Marshal(gateEvidence)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := evaluateEvent174ExecutionGate(in, in.admissionRaw, reusedRaw, 1_800_000_181); err == nil {
		t.Fatal("accepted Event174 execution gate evidence that reuses protected upstream evidence")
	}

	if err := json.Unmarshal(in.gateEvidenceRaw, &gateEvidence); err != nil {
		t.Fatal(err)
	}
	gateEvidence.RollbackPlanSHA256 = gateEvidence.DeterministicPreflightSHA256
	gateEvidence.EvidenceSHA256 = runtimeOperationalExecutionGateEvidenceIdentity(gateEvidence)
	duplicateRaw, err := json.Marshal(gateEvidence)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := evaluateEvent174ExecutionGate(in, in.admissionRaw, duplicateRaw, 1_800_000_181); err == nil {
		t.Fatal("accepted Event174 execution gate evidence with duplicate supporting evidence identity")
	}

	if err := json.Unmarshal(in.gateEvidenceRaw, &gateEvidence); err != nil {
		t.Fatal(err)
	}
	gateEvidence.RuntimeOperationalExecutionAlreadyAuthorized = true
	gateEvidence.EvidenceSHA256 = runtimeOperationalExecutionGateEvidenceIdentity(gateEvidence)
	widenedRaw, err := json.Marshal(gateEvidence)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := evaluateEvent174ExecutionGate(in, in.admissionRaw, widenedRaw, 1_800_000_181); err == nil {
		t.Fatal("accepted Event174 execution gate evidence that already widens runtime authority")
	}
}
