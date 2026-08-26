package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func testRuntimeEvidenceDevelopmentClosureFixture(t *testing.T) (RuntimeEvidenceHandoff, RuntimeEvidenceCollectorProvenance, RuntimeEvidenceCollectorContractAdmission, RuntimeEvidenceCaptureRequest, RuntimeEvidenceCaptureAuthorizationEvidence, RuntimeEvidenceCaptureAuthorizationAdmission, RuntimeEvidenceManualFeasibilityBundle, RuntimeEvidenceManualCaptureBundle, RuntimeEvidenceManualGateRequest, RuntimeEvidenceQualificationBlockade) {
	t.Helper()
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest := testRuntimeEvidenceQualificationBlockadeFixture(t)
	blockade, err := BuildEvent142RuntimeEvidenceQualificationBlockade(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest)
	if err != nil {
		t.Fatalf("BuildEvent142RuntimeEvidenceQualificationBlockade: %v", err)
	}
	return handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade
}

func TestRuntimeEvidenceDevelopmentClosureClosesOfflineChainWithoutExecutionAuthority(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade := testRuntimeEvidenceDevelopmentClosureFixture(t)
	closure, err := BuildEvent142RuntimeEvidenceDevelopmentClosure(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade)
	if err != nil {
		t.Fatalf("BuildEvent142RuntimeEvidenceDevelopmentClosure: %v", err)
	}

	if closure.SchemaVersion != RuntimeEvidenceDevelopmentClosureSchemaVersion || closure.QualificationBlockadeSHA256 != blockade.BlockadeSHA256 || closure.ManualGateRequestSHA256 != gateRequest.RequestSHA256 {
		t.Fatalf("runtime evidence development closure binding drift: %#v", closure)
	}
	if !reflect.DeepEqual(closure.ObservationRequirements, blockade.ObservationRequirements) || !reflect.DeepEqual(closure.BlockerCodes, blockade.BlockerCodes) || !reflect.DeepEqual(closure.RequiredCapabilityCodes, blockade.RequiredCapabilityCodes) {
		t.Fatalf("runtime evidence development closure scope drift: %#v", closure)
	}
	if closure.RequiredObservationCount != 5 || !closure.OfflineDevelopmentChainComplete || !closure.RuntimeEvidenceExecutionBlocked || !closure.CompleteEvidenceRequired || !closure.ExplicitPolicyChangeRequired || !closure.SeparateExecutionGateRequired || closure.NetworkRequired || closure.RuntimeQualificationPossible {
		t.Fatalf("runtime evidence development closure decision drift: %#v", closure)
	}
	if closure.PartialEvidenceMayQualify || closure.SyntheticSubstitutionMayQualify || closure.OfflineSubstitutionMayQualify || closure.ReadOnlyCollectorAloneMayQualify {
		t.Fatalf("runtime evidence development closure admitted an invalid evidence substitution: %#v", closure)
	}
	if closure.CaptureAttemptAuthorized || closure.ExecutionInstructionEmissionAuthorized || closure.CollectorExecutionAuthorized || closure.ManualOperatorRuntimeActionAuthorized || closure.GameOrMO2ReadAuthorized || closure.FilesystemWriteAuthorized || closure.ProviderCallsAuthorized || closure.NetworkCallsAuthorized || closure.ProcessTerminationAuthorized || closure.FormalProfileWriteAuthorized || closure.ModActivationAuthorized || closure.LOOTExecutionAuthorized || closure.LoadOrderApplyAuthorized || closure.AutomaticReplacementAuthorized || closure.AutomaticDeletionAuthorized || closure.RuntimeSupervisorIntegrationAuthorized || closure.CloudAutomaticInvocationAuthorized || closure.RealRuntimeQualificationEstablished || closure.RealRuntimeCapacityClaimed || closure.ProductionScopeIncluded {
		t.Fatalf("runtime evidence development closure opened execution or production authority: %#v", closure)
	}
	if !closure.DevelopmentEvidenceOnly || !closure.ProposalOnly {
		t.Fatalf("runtime evidence development closure lost development-only semantics: %#v", closure)
	}
	if !validUpperSHA256(closure.ClosureSHA256) || closure.ClosureSHA256 != runtimeEvidenceDevelopmentClosureIdentity(closure) {
		t.Fatalf("runtime evidence development closure identity drift: %#v", closure)
	}
}

func TestRuntimeEvidenceDevelopmentClosureIsDeterministic(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade := testRuntimeEvidenceDevelopmentClosureFixture(t)
	first, err := BuildEvent142RuntimeEvidenceDevelopmentClosure(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade)
	if err != nil {
		t.Fatalf("first closure: %v", err)
	}
	second, err := BuildEvent142RuntimeEvidenceDevelopmentClosure(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade)
	if err != nil {
		t.Fatalf("second closure: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("runtime evidence development closure is not deterministic:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func TestRuntimeEvidenceDevelopmentClosureRejectsBlockadeDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade := testRuntimeEvidenceDevelopmentClosureFixture(t)
	blockade.RequiredObservationCount--
	blockade.BlockadeSHA256 = runtimeEvidenceQualificationBlockadeIdentity(blockade)
	_, err := BuildEvent142RuntimeEvidenceDevelopmentClosure(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade)
	if err == nil || !strings.Contains(err.Error(), "qualification blockade does not match exact validated reconstruction") {
		t.Fatalf("expected blockade drift rejection, got %v", err)
	}
}

func TestRuntimeEvidenceDevelopmentClosureRejectsExecutionAuthorityDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade := testRuntimeEvidenceDevelopmentClosureFixture(t)
	blockade.ModActivationAuthorized = true
	blockade.BlockadeSHA256 = runtimeEvidenceQualificationBlockadeIdentity(blockade)
	_, err := BuildEvent142RuntimeEvidenceDevelopmentClosure(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest, blockade)
	if err == nil || !strings.Contains(err.Error(), "qualification blockade does not match exact validated reconstruction") {
		t.Fatalf("expected execution-authority drift rejection, got %v", err)
	}
}
