package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func testRuntimeEvidenceCaptureAuthorizationFixture(t *testing.T) (RuntimeEvidenceHandoff, RuntimeEvidenceCollectorProvenance, RuntimeEvidenceCollectorContractAdmission, RuntimeEvidenceCaptureRequest, RuntimeEvidenceCaptureAuthorizationEvidence) {
	t.Helper()
	handoff, provenance, collectorAdmission := testRuntimeEvidenceCaptureRequestFixture(t)
	request, err := BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, collectorAdmission)
	if err != nil {
		t.Fatalf("BuildEvent142RuntimeEvidenceCaptureRequest: %v", err)
	}
	authorization := RuntimeEvidenceCaptureAuthorizationEvidence{
		SchemaVersion:                      RuntimeEvidenceCaptureAuthorizationEvidenceSchemaVersion,
		CaptureRequestSHA256:               request.RequestSHA256,
		RuntimeEvidenceHandoffSHA256:       request.RuntimeEvidenceHandoffSHA256,
		CollectorProvenanceSHA256:          request.CollectorProvenanceSHA256,
		CollectorAdmissionSHA256:           request.CollectorAdmissionSHA256,
		AuthorizationID:                    "local_auth_event142_fixture",
		Platform:                           request.Platform,
		CollectionMode:                     request.CollectionMode,
		Scope:                              RuntimeEvidenceCaptureAuthorizationScopeReadOnlyObserver,
		ObservationRequirements:            append([]string(nil), request.ObservationRequirements...),
		AuthorizedUnix:                     handoff.EvaluationUnix + 60,
		ExpiresUnix:                        handoff.EvaluationUnix + 60 + 3600,
		LocalAuthorizationEvidenceSHA256:   hashRuntimeEvidenceCollectorValue("event142-local-authorization-fixture"),
		AuthorizationGranted:               true,
		ReadOnlyCollectorExecutionApproved: true,
		LocalRuntimeObservationApproved:    true,
	}
	authorization.AuthorizationSHA256 = runtimeEvidenceCaptureAuthorizationIdentity(authorization)
	return handoff, provenance, collectorAdmission, request, authorization
}

func TestRuntimeEvidenceCaptureAuthorizationEvidenceAdmitsStructureWithoutExecutionAuthority(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization := testRuntimeEvidenceCaptureAuthorizationFixture(t)
	admission, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err != nil {
		t.Fatalf("AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence: %v", err)
	}
	if admission.SchemaVersion != RuntimeEvidenceCaptureAuthorizationAdmissionSchemaVersion || admission.CaptureRequestSHA256 != request.RequestSHA256 || admission.AuthorizationSHA256 != authorization.AuthorizationSHA256 || admission.AuthorizationEvidenceSHA256 != authorization.LocalAuthorizationEvidenceSHA256 {
		t.Fatalf("authorization admission binding drift: %#v", admission)
	}
	if !admission.ExactUpstreamReconstructionVerified || !admission.AuthorizationEvidenceStructurallyValid || !admission.ObservationScopeExact || !admission.TimeWindowValid || !admission.ReadOnlyCollectorScopeVerified || !admission.SeparateLocalExecutionGateRequired || !admission.ProposalOnly {
		t.Fatalf("authorization admission did not preserve structural gate: %#v", admission)
	}
	if admission.CaptureAuthorized || admission.CollectorExecutionAuthorized || admission.LocalRuntimeObservationAuthorized || admission.GameOrMO2ReadAuthorized || admission.FilesystemWriteAuthorized || admission.ProviderCallsAuthorized || admission.NetworkCallsAuthorized || admission.ProcessTerminationAuthorized || admission.RuntimeActionAuthorized || admission.FormalProfileWriteAuthorized || admission.ModActivationAuthorized || admission.LOOTExecutionAuthorized || admission.LoadOrderApplyAuthorized || admission.AutomaticReplacementAuthorized || admission.AutomaticDeletionAuthorized || admission.RuntimeSupervisorIntegrationAuthorized || admission.CloudAutomaticInvocationAuthorized || admission.RealRuntimeQualificationEstablished || admission.RealRuntimeCapacityClaimed || admission.ProductionScopeIncluded {
		t.Fatalf("authorization admission opened execution or production authority: %#v", admission)
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != runtimeEvidenceCaptureAuthorizationAdmissionIdentity(admission) {
		t.Fatalf("authorization admission identity drift: %#v", admission)
	}
}

func TestRuntimeEvidenceCaptureAuthorizationEvidenceRejectsCaptureRequestDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization := testRuntimeEvidenceCaptureAuthorizationFixture(t)
	request.LocalRuntimeObservationAuthorized = true
	request.RequestSHA256 = runtimeEvidenceCaptureRequestIdentity(request)
	_, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err == nil || !strings.Contains(err.Error(), "capture request does not match exact validated reconstruction") {
		t.Fatalf("expected capture-request drift rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCaptureAuthorizationEvidenceRejectsPrivilegedScope(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization := testRuntimeEvidenceCaptureAuthorizationFixture(t)
	authorization.GameOrMO2ReadApproved = true
	authorization.AuthorizationSHA256 = runtimeEvidenceCaptureAuthorizationIdentity(authorization)
	_, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err == nil || !strings.Contains(err.Error(), "opens an unauthorized") {
		t.Fatalf("expected privileged authorization rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCaptureAuthorizationEvidenceRejectsOverlongOrInvalidWindow(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization := testRuntimeEvidenceCaptureAuthorizationFixture(t)
	authorization.ExpiresUnix = authorization.AuthorizedUnix + maxRuntimeEvidenceCaptureAuthorizationTTLSeconds + 1
	authorization.AuthorizationSHA256 = runtimeEvidenceCaptureAuthorizationIdentity(authorization)
	_, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err == nil || !strings.Contains(err.Error(), "TTL exceeds bounded maximum") {
		t.Fatalf("expected TTL rejection, got %v", err)
	}

	authorization.ExpiresUnix = authorization.AuthorizedUnix
	authorization.AuthorizationSHA256 = runtimeEvidenceCaptureAuthorizationIdentity(authorization)
	_, err = AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err == nil || !strings.Contains(err.Error(), "time window is invalid") {
		t.Fatalf("expected invalid-window rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCaptureAuthorizationEvidenceRequiresExactObservationScope(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization := testRuntimeEvidenceCaptureAuthorizationFixture(t)
	authorization.ObservationRequirements = authorization.ObservationRequirements[:len(authorization.ObservationRequirements)-1]
	authorization.AuthorizationSHA256 = runtimeEvidenceCaptureAuthorizationIdentity(authorization)
	_, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err == nil || !strings.Contains(err.Error(), "observation scope mismatch") {
		t.Fatalf("expected observation-scope rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCaptureAuthorizationEvidenceIsDeterministicAcrossObservationOrder(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization := testRuntimeEvidenceCaptureAuthorizationFixture(t)
	first, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err != nil {
		t.Fatalf("first authorization admission: %v", err)
	}
	for left, right := 0, len(authorization.ObservationRequirements)-1; left < right; left, right = left+1, right-1 {
		authorization.ObservationRequirements[left], authorization.ObservationRequirements[right] = authorization.ObservationRequirements[right], authorization.ObservationRequirements[left]
	}
	authorization.AuthorizationSHA256 = runtimeEvidenceCaptureAuthorizationIdentity(authorization)
	second, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err != nil {
		t.Fatalf("second authorization admission: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("authorization admission input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func TestRuntimeEvidenceCaptureAuthorizationEvidenceRejectsAuthorizationIdentityDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization := testRuntimeEvidenceCaptureAuthorizationFixture(t)
	authorization.AuthorizationSHA256 = hashRuntimeEvidenceCollectorValue("different-authorization-identity")
	_, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err == nil || !strings.Contains(err.Error(), "authorization_sha256 identity drift") {
		t.Fatalf("expected authorization identity rejection, got %v", err)
	}
}
