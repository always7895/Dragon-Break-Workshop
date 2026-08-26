package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func testRuntimeEvidenceManualGateRequestFixture(t *testing.T) (RuntimeEvidenceHandoff, RuntimeEvidenceCollectorProvenance, RuntimeEvidenceCollectorContractAdmission, RuntimeEvidenceCaptureRequest, RuntimeEvidenceCaptureAuthorizationEvidence, RuntimeEvidenceCaptureAuthorizationAdmission, RuntimeEvidenceManualFeasibilityBundle, RuntimeEvidenceManualCaptureBundle) {
	t.Helper()
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility := testRuntimeEvidenceManualCaptureBundleFixture(t)
	captureBundle, err := BuildEvent142ManualLocalEvidenceCaptureBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility)
	if err != nil {
		t.Fatalf("BuildEvent142ManualLocalEvidenceCaptureBundle: %v", err)
	}
	return handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle
}

func TestRuntimeEvidenceManualGateRequestDerivesMinimumBlockedScopeWithoutAuthority(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle := testRuntimeEvidenceManualGateRequestFixture(t)
	gateRequest, err := BuildEvent142ManualLocalRuntimeGateRequest(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle)
	if err != nil {
		t.Fatalf("BuildEvent142ManualLocalRuntimeGateRequest: %v", err)
	}
	if gateRequest.SchemaVersion != RuntimeEvidenceManualGateRequestSchemaVersion || gateRequest.ManualFeasibilityBundleSHA256 != feasibility.BundleSHA256 || gateRequest.ManualCaptureBundleSHA256 != captureBundle.BundleSHA256 {
		t.Fatalf("manual gate request binding drift: %#v", gateRequest)
	}
	if len(gateRequest.ObservationRequirements) != 5 || gateRequest.BlockedObservationCount != 5 || !gateRequest.ManualOperatorRuntimeActionRequired || !gateRequest.CandidateActivationRequired || !gateRequest.FilesystemMutationRequired || gateRequest.NetworkRequired {
		t.Fatalf("minimum blocked capability scope drift: %#v", gateRequest)
	}
	if !gateRequest.SeparateExplicitHumanAuthorizationReq || !gateRequest.AuthorizationDecisionReady || !gateRequest.BlockedByStandingSafetyBoundary || !gateRequest.DevelopmentEvidenceOnly || !gateRequest.ProposalOnly {
		t.Fatalf("manual gate request did not preserve decision-only state: %#v", gateRequest)
	}
	if gateRequest.CaptureAttemptAuthorized || gateRequest.ExecutionInstructionEmissionAuthorized || gateRequest.CollectorExecutionAuthorized || gateRequest.ManualOperatorRuntimeActionAuthorized || gateRequest.GameOrMO2ReadAuthorized || gateRequest.FilesystemWriteAuthorized || gateRequest.ProviderCallsAuthorized || gateRequest.NetworkCallsAuthorized || gateRequest.ProcessTerminationAuthorized || gateRequest.FormalProfileWriteAuthorized || gateRequest.ModActivationAuthorized || gateRequest.LOOTExecutionAuthorized || gateRequest.LoadOrderApplyAuthorized || gateRequest.AutomaticReplacementAuthorized || gateRequest.AutomaticDeletionAuthorized || gateRequest.RuntimeSupervisorIntegrationAuthorized || gateRequest.CloudAutomaticInvocationAuthorized || gateRequest.RealRuntimeQualificationEstablished || gateRequest.RealRuntimeCapacityClaimed || gateRequest.ProductionScopeIncluded {
		t.Fatalf("manual gate request opened execution or production authority: %#v", gateRequest)
	}
	if !validUpperSHA256(gateRequest.RequestSHA256) || gateRequest.RequestSHA256 != runtimeEvidenceManualGateRequestIdentity(gateRequest) {
		t.Fatalf("manual gate request identity drift: %#v", gateRequest)
	}
}

func TestRuntimeEvidenceManualGateRequestRejectsCaptureBundleDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle := testRuntimeEvidenceManualGateRequestFixture(t)
	captureBundle.BlockedObservationCount--
	captureBundle.BundleSHA256 = runtimeEvidenceManualCaptureBundleIdentity(captureBundle)
	_, err := BuildEvent142ManualLocalRuntimeGateRequest(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle)
	if err == nil || !strings.Contains(err.Error(), "manual capture bundle does not match exact validated reconstruction") {
		t.Fatalf("expected capture-bundle drift rejection, got %v", err)
	}
}

func TestRuntimeEvidenceManualGateRequestRejectsUnexpectedNetworkRequirement(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle := testRuntimeEvidenceManualGateRequestFixture(t)
	feasibility.Observations[0].NetworkRequired = true
	feasibility.BundleSHA256 = runtimeEvidenceManualFeasibilityBundleIdentity(feasibility)
	captureBundle, err := BuildEvent142ManualLocalEvidenceCaptureBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility)
	if err == nil || captureBundle.BundleSHA256 != "" {
		t.Fatalf("expected exact feasibility reconstruction to reject network drift, got bundle=%#v err=%v", captureBundle, err)
	}
}

func TestRuntimeEvidenceManualGateRequestIsDeterministic(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle := testRuntimeEvidenceManualGateRequestFixture(t)
	first, err := BuildEvent142ManualLocalRuntimeGateRequest(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle)
	if err != nil {
		t.Fatalf("first request: %v", err)
	}
	second, err := BuildEvent142ManualLocalRuntimeGateRequest(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, feasibility, captureBundle)
	if err != nil {
		t.Fatalf("second request: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("manual gate request is not deterministic:\nfirst=%#v\nsecond=%#v", first, second)
	}
}
