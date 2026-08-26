package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func testRuntimeEvidenceCaptureRequestFixture(t *testing.T) (RuntimeEvidenceHandoff, RuntimeEvidenceCollectorProvenance, RuntimeEvidenceCollectorContractAdmission) {
	t.Helper()
	handoff, provenance := testRuntimeEvidenceCollectorProvenanceFixture(t)
	admission, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err != nil {
		t.Fatalf("AdmitEvent142RuntimeEvidenceCollectorContract: %v", err)
	}
	return handoff, provenance, admission
}

func TestRuntimeEvidenceCaptureRequestBuildsDeterministicUnauthorizedHandoff(t *testing.T) {
	handoff, provenance, admission := testRuntimeEvidenceCaptureRequestFixture(t)
	request, err := BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, admission)
	if err != nil {
		t.Fatalf("BuildEvent142RuntimeEvidenceCaptureRequest: %v", err)
	}
	if request.SchemaVersion != RuntimeEvidenceCaptureRequestSchemaVersion || request.RuntimeEvidenceHandoffSHA256 != handoff.HandoffSHA256 || request.CollectorProvenanceSHA256 != provenance.ProvenanceSHA256 || request.CollectorAdmissionSHA256 != admission.AdmissionSHA256 {
		t.Fatalf("capture request upstream binding drift: %#v", request)
	}
	if !request.LocalWindowsEvidenceRequired || !request.SeparateLocalAuthorizationEvidenceRequired || !request.ProposalOnly {
		t.Fatalf("capture request did not preserve local-evidence gate: %#v", request)
	}
	if request.CollectorExecutionAuthorized || request.LocalRuntimeObservationAuthorized || request.GameOrMO2ReadAuthorized || request.FilesystemWriteAuthorized || request.ProviderCallsAuthorized || request.NetworkCallsAuthorized || request.ProcessTerminationAuthorized || request.RuntimeActionAuthorized || request.FormalProfileWriteAuthorized || request.ModActivationAuthorized || request.LOOTExecutionAuthorized || request.LoadOrderApplyAuthorized || request.AutomaticReplacementAuthorized || request.AutomaticDeletionAuthorized || request.RuntimeSupervisorIntegrationAuthorized || request.CloudAutomaticInvocationAuthorized || request.RealRuntimeQualificationEstablished || request.RealRuntimeCapacityClaimed || request.ProductionScopeIncluded {
		t.Fatalf("capture request opened runtime or production authority: %#v", request)
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != runtimeEvidenceCaptureRequestIdentity(request) {
		t.Fatalf("capture request identity drift: %#v", request)
	}
}

func TestRuntimeEvidenceCaptureRequestRejectsCollectorAdmissionDrift(t *testing.T) {
	handoff, provenance, admission := testRuntimeEvidenceCaptureRequestFixture(t)
	admission.CaptureAuthorized = true
	admission.AdmissionSHA256 = runtimeEvidenceCollectorAdmissionIdentity(admission)
	_, err := BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, admission)
	if err == nil || !strings.Contains(err.Error(), "does not match exact validated reconstruction") {
		t.Fatalf("expected collector admission drift rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCaptureRequestRejectsCollectorProvenanceDrift(t *testing.T) {
	handoff, provenance, admission := testRuntimeEvidenceCaptureRequestFixture(t)
	provenance.Reviewed = false
	provenance.ProvenanceSHA256 = runtimeEvidenceCollectorProvenanceIdentity(provenance)
	_, err := BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, admission)
	if err == nil || !strings.Contains(err.Error(), "collector contract") {
		t.Fatalf("expected collector provenance rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCaptureRequestRequiresExactObservationCoverage(t *testing.T) {
	_, provenance, _ := testRuntimeEvidenceCaptureRequestFixture(t)
	handoff, _ := testRuntimeEvidenceCollectorProvenanceFixture(t)
	provenance.ObservationRequirements = provenance.ObservationRequirements[:len(provenance.ObservationRequirements)-1]
	provenance.ProvenanceSHA256 = runtimeEvidenceCollectorProvenanceIdentity(provenance)
	admission, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err == nil || admission.AdmissionSHA256 != "" {
		t.Fatalf("expected incomplete collector coverage to fail closed, admission=%#v err=%v", admission, err)
	}
}

func TestRuntimeEvidenceCaptureRequestIsDeterministicAcrossInputOrder(t *testing.T) {
	handoff, provenance, admission := testRuntimeEvidenceCaptureRequestFixture(t)
	first, err := BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, admission)
	if err != nil {
		t.Fatalf("first capture request: %v", err)
	}
	for left, right := 0, len(provenance.ObservationRequirements)-1; left < right; left, right = left+1, right-1 {
		provenance.ObservationRequirements[left], provenance.ObservationRequirements[right] = provenance.ObservationRequirements[right], provenance.ObservationRequirements[left]
	}
	secondAdmission, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err != nil {
		t.Fatalf("reordered collector admission: %v", err)
	}
	second, err := BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, secondAdmission)
	if err != nil {
		t.Fatalf("second capture request: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("capture request input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}
