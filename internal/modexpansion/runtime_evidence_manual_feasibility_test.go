package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func testRuntimeEvidenceManualFeasibilityFixture(t *testing.T) (RuntimeEvidenceHandoff, RuntimeEvidenceCollectorProvenance, RuntimeEvidenceCollectorContractAdmission, RuntimeEvidenceCaptureRequest, RuntimeEvidenceCaptureAuthorizationEvidence, RuntimeEvidenceCaptureAuthorizationAdmission) {
	t.Helper()
	handoff, provenance, collectorAdmission, request, authorization := testRuntimeEvidenceCaptureAuthorizationFixture(t)
	authorizationAdmission, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err != nil {
		t.Fatalf("AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence: %v", err)
	}
	return handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission
}

func TestRuntimeEvidenceManualFeasibilityBundleFailsClosedUnderStandingBoundary(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission := testRuntimeEvidenceManualFeasibilityFixture(t)
	bundle, err := BuildEvent142ManualLocalEvidenceFeasibilityBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission)
	if err != nil {
		t.Fatalf("BuildEvent142ManualLocalEvidenceFeasibilityBundle: %v", err)
	}
	if bundle.SchemaVersion != RuntimeEvidenceManualFeasibilityBundleSchemaVersion || bundle.RuntimeEvidenceHandoffSHA256 != handoff.HandoffSHA256 || bundle.CaptureRequestSHA256 != request.RequestSHA256 || bundle.AuthorizationAdmissionSHA256 != authorizationAdmission.AdmissionSHA256 {
		t.Fatalf("manual feasibility binding drift: %#v", bundle)
	}
	if !bundle.ObservationCoverageComplete || !bundle.DevelopmentEvidenceOnly || len(bundle.Observations) != len(request.ObservationRequirements) {
		t.Fatalf("manual feasibility coverage incomplete: %#v", bundle)
	}
	if bundle.FeasibleObservationCount != 0 || bundle.BlockedObservationCount != len(request.ObservationRequirements) || bundle.CaptureReadyUnderStandingBoundary {
		t.Fatalf("standing boundary was not enforced fail closed: %#v", bundle)
	}
	if bundle.CollectorExecutionAuthorized || bundle.ManualOperatorRuntimeActionAuthorized || bundle.GameOrMO2ReadAuthorized || bundle.FilesystemWriteAuthorized || bundle.ModActivationAuthorized || bundle.LOOTExecutionAuthorized || bundle.LoadOrderApplyAuthorized || bundle.AutomaticReplacementAuthorized || bundle.AutomaticDeletionAuthorized || bundle.RuntimeSupervisorIntegrationAuthorized || bundle.CloudAutomaticInvocationAuthorized || bundle.RealRuntimeQualificationEstablished || bundle.RealRuntimeCapacityClaimed || bundle.ProductionScopeIncluded {
		t.Fatalf("manual feasibility bundle opened execution or production authority: %#v", bundle)
	}
	for _, observation := range bundle.Observations {
		if observation.FeasibleUnderStandingBoundary || len(observation.BlockerCodes) == 0 || !observation.ManualOperatorRuntimeActionRequired || !observation.CandidateActivationRequired {
			t.Fatalf("observation did not preserve the standing-boundary blocker: %#v", observation)
		}
	}
	if !validUpperSHA256(bundle.BundleSHA256) || bundle.BundleSHA256 != runtimeEvidenceManualFeasibilityBundleIdentity(bundle) {
		t.Fatalf("manual feasibility identity drift: %#v", bundle)
	}
}

func TestRuntimeEvidenceManualFeasibilityBundleAccountsFilesystemMutationRequirements(t *testing.T) {
	_, _, _, request, _, _ := testRuntimeEvidenceManualFeasibilityFixture(t)
	seen := make(map[string]RuntimeEvidenceObservationFeasibility)
	for _, requirement := range request.ObservationRequirements {
		observation, err := classifyRuntimeEvidenceObservationFeasibility(requirement)
		if err != nil {
			t.Fatalf("classify %q: %v", requirement, err)
		}
		seen[requirement] = observation
	}
	for _, requirement := range []string{"rollback_recovery_check", "save_load_smoke"} {
		observation := seen[requirement]
		if !observation.FilesystemMutationRequired || !containsRuntimeEvidenceManualFeasibilityString(observation.BlockerCodes, RuntimeEvidenceBlockerStandingFilesystem) {
			t.Fatalf("filesystem mutation blocker missing for %q: %#v", requirement, observation)
		}
	}
}

func TestRuntimeEvidenceManualFeasibilityBundleRejectsCaptureRequestDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission := testRuntimeEvidenceManualFeasibilityFixture(t)
	request.RuntimeActionAuthorized = true
	request.RequestSHA256 = runtimeEvidenceCaptureRequestIdentity(request)
	_, err := BuildEvent142ManualLocalEvidenceFeasibilityBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission)
	if err == nil || !strings.Contains(err.Error(), "capture request does not match exact validated reconstruction") {
		t.Fatalf("expected capture-request drift rejection, got %v", err)
	}
}

func TestRuntimeEvidenceManualFeasibilityBundleRejectsAuthorizationAdmissionDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission := testRuntimeEvidenceManualFeasibilityFixture(t)
	authorizationAdmission.AdmissionSHA256 = hashRuntimeEvidenceCollectorValue("event142-manual-feasibility-drift")
	_, err := BuildEvent142ManualLocalEvidenceFeasibilityBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission)
	if err == nil || !strings.Contains(err.Error(), "authorization admission does not match exact validated reconstruction") {
		t.Fatalf("expected authorization-admission drift rejection, got %v", err)
	}
}

func TestRuntimeEvidenceManualFeasibilityBundleRejectsUnknownObservationRequirement(t *testing.T) {
	_, err := classifyRuntimeEvidenceObservationFeasibility("unreviewed_runtime_probe")
	if err == nil || !strings.Contains(err.Error(), "unsupported observation requirement") {
		t.Fatalf("expected unsupported-observation rejection, got %v", err)
	}
}

func TestRuntimeEvidenceManualFeasibilityBundleIsDeterministicAcrossObservationOrder(t *testing.T) {
	handoff, provenance, _, _, authorization, _ := testRuntimeEvidenceManualFeasibilityFixture(t)
	collectorAdmission, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err != nil {
		t.Fatalf("first collector admission: %v", err)
	}
	request, err := BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, collectorAdmission)
	if err != nil {
		t.Fatalf("first capture request: %v", err)
	}
	authorization.CaptureRequestSHA256 = request.RequestSHA256
	authorization.RuntimeEvidenceHandoffSHA256 = request.RuntimeEvidenceHandoffSHA256
	authorization.CollectorProvenanceSHA256 = request.CollectorProvenanceSHA256
	authorization.CollectorAdmissionSHA256 = request.CollectorAdmissionSHA256
	authorization.ObservationRequirements = append([]string(nil), request.ObservationRequirements...)
	authorization.AuthorizationSHA256 = runtimeEvidenceCaptureAuthorizationIdentity(authorization)
	authorizationAdmission, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err != nil {
		t.Fatalf("first authorization admission: %v", err)
	}
	first, err := BuildEvent142ManualLocalEvidenceFeasibilityBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission)
	if err != nil {
		t.Fatalf("first manual feasibility bundle: %v", err)
	}

	for left, right := 0, len(provenance.ObservationRequirements)-1; left < right; left, right = left+1, right-1 {
		provenance.ObservationRequirements[left], provenance.ObservationRequirements[right] = provenance.ObservationRequirements[right], provenance.ObservationRequirements[left]
	}
	provenance.ProvenanceSHA256 = runtimeEvidenceCollectorProvenanceIdentity(provenance)
	collectorAdmission, err = AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err != nil {
		t.Fatalf("second collector admission: %v", err)
	}
	request, err = BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, collectorAdmission)
	if err != nil {
		t.Fatalf("second capture request: %v", err)
	}
	authorization.CaptureRequestSHA256 = request.RequestSHA256
	authorization.RuntimeEvidenceHandoffSHA256 = request.RuntimeEvidenceHandoffSHA256
	authorization.CollectorProvenanceSHA256 = request.CollectorProvenanceSHA256
	authorization.CollectorAdmissionSHA256 = request.CollectorAdmissionSHA256
	authorization.ObservationRequirements = append([]string(nil), request.ObservationRequirements...)
	for left, right := 0, len(authorization.ObservationRequirements)-1; left < right; left, right = left+1, right-1 {
		authorization.ObservationRequirements[left], authorization.ObservationRequirements[right] = authorization.ObservationRequirements[right], authorization.ObservationRequirements[left]
	}
	authorization.AuthorizationSHA256 = runtimeEvidenceCaptureAuthorizationIdentity(authorization)
	authorizationAdmission, err = AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err != nil {
		t.Fatalf("second authorization admission: %v", err)
	}
	second, err := BuildEvent142ManualLocalEvidenceFeasibilityBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission)
	if err != nil {
		t.Fatalf("second manual feasibility bundle: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("observation-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func containsRuntimeEvidenceManualFeasibilityString(values []string, target string) bool {
	for _, value := range values {
		if value == target {
			return true
		}
	}
	return false
}
