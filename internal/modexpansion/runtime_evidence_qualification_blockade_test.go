package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func testRuntimeEvidenceQualificationBlockadeFixture(t *testing.T) (RuntimeEvidenceHandoff, RuntimeEvidenceCollectorProvenance, RuntimeEvidenceCollectorContractAdmission, RuntimeEvidenceCaptureRequest, RuntimeEvidenceCaptureAuthorizationEvidence, RuntimeEvidenceCaptureAuthorizationAdmission, RuntimeEvidenceManualFeasibilityBundle, RuntimeEvidenceManualCaptureBundle, RuntimeEvidenceManualGateRequest) {
	t.Helper()
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle := testRuntimeEvidenceManualGateRequestFixture(t)
	gateRequest, err := BuildEvent142ManualLocalRuntimeGateRequest(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle)
	if err != nil {
		t.Fatalf("BuildEvent142ManualLocalRuntimeGateRequest: %v", err)
	}
	return handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest
}

func TestRuntimeEvidenceQualificationBlockadeProvesNoQualificationPathUnderStandingBoundary(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest := testRuntimeEvidenceQualificationBlockadeFixture(t)
	blockade, err := BuildEvent142RuntimeEvidenceQualificationBlockade(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest)
	if err != nil {
		t.Fatalf("BuildEvent142RuntimeEvidenceQualificationBlockade: %v", err)
	}

	expectedRequirements := []string{
		"critical_error_scan",
		"resource_pressure_observation",
		"rollback_recovery_check",
		"save_load_smoke",
		"startup_smoke",
	}
	expectedBlockers := []string{
		RuntimeEvidenceBlockerStandingFilesystem,
		RuntimeEvidenceBlockerStandingModActivation,
		RuntimeEvidenceBlockerStandingRuntimeAction,
	}
	expectedCapabilities := []string{
		RuntimeEvidenceCapabilityCandidateActivation,
		RuntimeEvidenceCapabilityFilesystemMutation,
		RuntimeEvidenceCapabilityManualRuntimeAction,
	}
	if blockade.SchemaVersion != RuntimeEvidenceQualificationBlockadeSchemaVersion || blockade.ManualGateRequestSHA256 != gateRequest.RequestSHA256 {
		t.Fatalf("qualification blockade binding drift: %#v", blockade)
	}
	if !reflect.DeepEqual(blockade.ObservationRequirements, expectedRequirements) || !reflect.DeepEqual(blockade.BlockerCodes, expectedBlockers) || !reflect.DeepEqual(blockade.RequiredCapabilityCodes, expectedCapabilities) {
		t.Fatalf("qualification blockade scope drift: %#v", blockade)
	}
	if blockade.RequiredObservationCount != 5 || blockade.BlockedObservationCount != 5 || !blockade.AllRequiredObservationsBlocked || !blockade.CompleteEvidenceRequired || blockade.StandingBoundarySatisfiable || blockade.RuntimeQualificationPossible || !blockade.QualificationBlocked || !blockade.ExplicitPolicyChangeRequired || !blockade.SeparateExecutionGateRequired || blockade.NetworkRequired {
		t.Fatalf("qualification blockade decision drift: %#v", blockade)
	}
	if blockade.PartialEvidenceMayQualify || blockade.SyntheticSubstitutionMayQualify || blockade.OfflineSubstitutionMayQualify || blockade.ReadOnlyCollectorAloneMayQualify {
		t.Fatalf("qualification blockade admitted an invalid evidence substitution: %#v", blockade)
	}
	if blockade.CaptureAttemptAuthorized || blockade.ExecutionInstructionEmissionAuthorized || blockade.CollectorExecutionAuthorized || blockade.ManualOperatorRuntimeActionAuthorized || blockade.GameOrMO2ReadAuthorized || blockade.FilesystemWriteAuthorized || blockade.ProviderCallsAuthorized || blockade.NetworkCallsAuthorized || blockade.ProcessTerminationAuthorized || blockade.FormalProfileWriteAuthorized || blockade.ModActivationAuthorized || blockade.LOOTExecutionAuthorized || blockade.LoadOrderApplyAuthorized || blockade.AutomaticReplacementAuthorized || blockade.AutomaticDeletionAuthorized || blockade.RuntimeSupervisorIntegrationAuthorized || blockade.CloudAutomaticInvocationAuthorized || blockade.RealRuntimeQualificationEstablished || blockade.RealRuntimeCapacityClaimed || blockade.ProductionScopeIncluded {
		t.Fatalf("qualification blockade opened execution or production authority: %#v", blockade)
	}
	if !blockade.DevelopmentEvidenceOnly || !blockade.ProposalOnly {
		t.Fatalf("qualification blockade lost development-only semantics: %#v", blockade)
	}
	if !validUpperSHA256(blockade.BlockadeSHA256) || blockade.BlockadeSHA256 != runtimeEvidenceQualificationBlockadeIdentity(blockade) {
		t.Fatalf("qualification blockade identity drift: %#v", blockade)
	}
}

func TestRuntimeEvidenceQualificationBlockadeIsDeterministic(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest := testRuntimeEvidenceQualificationBlockadeFixture(t)
	first, err := BuildEvent142RuntimeEvidenceQualificationBlockade(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest)
	if err != nil {
		t.Fatalf("first blockade: %v", err)
	}
	second, err := BuildEvent142RuntimeEvidenceQualificationBlockade(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest)
	if err != nil {
		t.Fatalf("second blockade: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("qualification blockade is not deterministic:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func TestRuntimeEvidenceQualificationBlockadeRejectsGateRequestDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest := testRuntimeEvidenceQualificationBlockadeFixture(t)
	gateRequest.BlockedObservationCount--
	gateRequest.RequestSHA256 = runtimeEvidenceManualGateRequestIdentity(gateRequest)
	_, err := BuildEvent142RuntimeEvidenceQualificationBlockade(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest)
	if err == nil || !strings.Contains(err.Error(), "manual gate request does not match exact validated reconstruction") {
		t.Fatalf("expected gate-request drift rejection, got %v", err)
	}
}

func TestRuntimeEvidenceQualificationBlockadeRejectsExecutionAuthorityDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest := testRuntimeEvidenceQualificationBlockadeFixture(t)
	gateRequest.ModActivationAuthorized = true
	gateRequest.RequestSHA256 = runtimeEvidenceManualGateRequestIdentity(gateRequest)
	_, err := BuildEvent142RuntimeEvidenceQualificationBlockade(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle, gateRequest)
	if err == nil || !strings.Contains(err.Error(), "manual gate request does not match exact validated reconstruction") {
		t.Fatalf("expected execution-authority drift rejection, got %v", err)
	}
}
