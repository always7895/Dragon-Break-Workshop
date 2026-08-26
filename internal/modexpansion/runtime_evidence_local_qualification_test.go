package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func testRuntimeEvidenceLocalQualificationFixture(t *testing.T) (RuntimeEvidenceHandoff, RuntimeEvidenceCollectorProvenance, RuntimeEvidenceCollectorContractAdmission, RuntimeEvidenceCaptureRequest, RuntimeEvidenceCaptureAuthorizationEvidence, RuntimeEvidenceCaptureAuthorizationAdmission, FutureRuntimeEvidencePacket, RuntimeEvidenceLocalExecutionAttestation) {
	t.Helper()
	handoff, provenance, collectorAdmission, request, authorization := testRuntimeEvidenceCaptureAuthorizationFixture(t)
	authorizationAdmission, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err != nil {
		t.Fatalf("AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence: %v", err)
	}
	packet := FutureRuntimeEvidencePacket{
		SchemaVersion:                FutureRuntimeEvidencePacketSchemaVersion,
		RuntimeEvidenceHandoffSHA256: handoff.HandoffSHA256,
		EvaluationUnix:               authorization.AuthorizedUnix + 120,
		CollectionKind:               RuntimeEvidenceCollectionLocalWindows,
		CollectorEvidenceSHA256:      provenance.CollectorBinarySHA256,
	}
	for _, candidateRequest := range handoff.Candidates {
		candidate := RuntimeEvidenceCandidatePacket{
			CandidateID:             candidateRequest.CandidateID,
			CandidateIdentitySHA256: candidateRequest.CandidateIdentitySHA256,
			CanaryReviewSHA256:      candidateRequest.CanaryReviewSHA256,
		}
		for _, requirement := range candidateRequest.ObservationRequirements {
			candidate.Observations = append(candidate.Observations, RuntimeEvidenceObservation{
				Requirement:    requirement,
				Status:         RuntimeEvidenceObservationPass,
				EvidenceSHA256: testRuntimeEvidencePacketHash(candidateRequest.CandidateID + ":local:" + requirement),
				EvidenceBytes:  8192,
				ObservedUnix:   packet.EvaluationUnix - 1,
				TTLSeconds:     3600,
				Trusted:        true,
				Complete:       true,
			})
		}
		packet.Candidates = append(packet.Candidates, candidate)
	}
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)

	execution := RuntimeEvidenceLocalExecutionAttestation{
		SchemaVersion:                   RuntimeEvidenceLocalExecutionAttestationSchemaVersion,
		CaptureRequestSHA256:            request.RequestSHA256,
		AuthorizationSHA256:             authorization.AuthorizationSHA256,
		AuthorizationAdmissionSHA256:    authorizationAdmission.AdmissionSHA256,
		CollectorProvenanceSHA256:       provenance.ProvenanceSHA256,
		CollectorAdmissionSHA256:        collectorAdmission.AdmissionSHA256,
		CollectorBinarySHA256:           provenance.CollectorBinarySHA256,
		RuntimeEvidencePacketSHA256:     packet.PacketSHA256,
		ExecutionID:                     "local_execution_event142_fixture",
		ExecutionMode:                   RuntimeEvidenceLocalExecutionModeManualWindows,
		ObservationRequirements:         append([]string(nil), request.ObservationRequirements...),
		StartedUnix:                     authorization.AuthorizedUnix + 30,
		CompletedUnix:                   packet.EvaluationUnix - 1,
		ManualLocalInvocation:           true,
		CollectorExitCode:               0,
		LocalWindowsExecutionObserved:   true,
		ExecutionEvidenceTrusted:        true,
		ExecutionEvidenceComplete:       true,
		IndependentLocalReviewCompleted: true,
		ExecutionEvidenceSHA256:         hashRuntimeEvidenceCollectorValue("event142-local-execution-evidence-fixture"),
	}
	execution.AttestationSHA256 = runtimeEvidenceLocalExecutionAttestationIdentity(execution)
	return handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution
}

func TestRuntimeEvidenceLocalQualificationAcceptsExactBoundedEvidenceWithoutActionAuthority(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution := testRuntimeEvidenceLocalQualificationFixture(t)
	qualification, err := QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err != nil {
		t.Fatalf("QualifyEvent142LocalRuntimeEvidence: %v", err)
	}
	if qualification.SchemaVersion != RuntimeEvidenceLocalQualificationSchemaVersion || qualification.RuntimeEvidenceHandoffSHA256 != handoff.HandoffSHA256 || qualification.RuntimeEvidencePacketSHA256 != packet.PacketSHA256 || qualification.LocalExecutionAttestationSHA256 != execution.AttestationSHA256 {
		t.Fatalf("qualification binding drift: %#v", qualification)
	}
	if !qualification.ExactUpstreamReconstructionVerified || !qualification.CollectorBinaryBindingVerified || !qualification.AuthorizationVerified || !qualification.LocalExecutionAttestationVerified || !qualification.ObservationScopeExact || !qualification.LocalRuntimeCaptureVerified || !qualification.CollectorAuthorizationVerified || !qualification.AllObservationsPass || !qualification.RealRuntimeQualificationEstablished || !qualification.DevelopmentEvidenceOnly {
		t.Fatalf("qualification evidence was not preserved: %#v", qualification)
	}
	if qualification.RealRuntimeCapacityClaimed || qualification.RuntimeActionAuthorized || qualification.FilesystemWriteAuthorized || qualification.FormalProfileWriteAuthorized || qualification.ModActivationAuthorized || qualification.LOOTExecutionAuthorized || qualification.LoadOrderApplyAuthorized || qualification.AutomaticReplacementAuthorized || qualification.AutomaticDeletionAuthorized || qualification.RuntimeSupervisorIntegrationAuthorized || qualification.CloudAutomaticInvocationAuthorized || qualification.ProductionScopeIncluded {
		t.Fatalf("qualification opened runtime or production authority: %#v", qualification)
	}
	if !validUpperSHA256(qualification.QualificationSHA256) || qualification.QualificationSHA256 != runtimeEvidenceLocalQualificationIdentity(qualification) {
		t.Fatalf("qualification identity drift: %#v", qualification)
	}
}

func TestRuntimeEvidenceLocalQualificationRejectsSyntheticExecutionAttestation(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution := testRuntimeEvidenceLocalQualificationFixture(t)
	execution.SyntheticValidationFixture = true
	execution.AttestationSHA256 = runtimeEvidenceLocalExecutionAttestationIdentity(execution)
	_, err := QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err == nil || !strings.Contains(err.Error(), "synthetic validation fixture cannot establish") {
		t.Fatalf("expected synthetic-execution rejection, got %v", err)
	}
}

func TestRuntimeEvidenceLocalQualificationRejectsCollectorBindingDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution := testRuntimeEvidenceLocalQualificationFixture(t)
	packet.CollectorEvidenceSHA256 = hashRuntimeEvidenceCollectorValue("different-collector-binary")
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	execution.RuntimeEvidencePacketSHA256 = packet.PacketSHA256
	execution.AttestationSHA256 = runtimeEvidenceLocalExecutionAttestationIdentity(execution)
	_, err := QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err == nil || !strings.Contains(err.Error(), "collector binding drift") {
		t.Fatalf("expected collector-binding rejection, got %v", err)
	}
}

func TestRuntimeEvidenceLocalQualificationPreservesFailedObservationWithoutQualification(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution := testRuntimeEvidenceLocalQualificationFixture(t)
	packet.Candidates[0].Observations[0].Status = RuntimeEvidenceObservationFail
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	execution.RuntimeEvidencePacketSHA256 = packet.PacketSHA256
	execution.AttestationSHA256 = runtimeEvidenceLocalExecutionAttestationIdentity(execution)
	qualification, err := QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err != nil {
		t.Fatalf("QualifyEvent142LocalRuntimeEvidence: %v", err)
	}
	if qualification.AllObservationsPass || qualification.RealRuntimeQualificationEstablished || qualification.RuntimeActionAuthorized {
		t.Fatalf("failed observation was converted into runtime qualification: %#v", qualification)
	}
}

func TestRuntimeEvidenceLocalQualificationRejectsForbiddenCollectorAction(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution := testRuntimeEvidenceLocalQualificationFixture(t)
	execution.RuntimeActionPerformed = true
	execution.AttestationSHA256 = runtimeEvidenceLocalExecutionAttestationIdentity(execution)
	_, err := QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err == nil || !strings.Contains(err.Error(), "forbidden collector or production action") {
		t.Fatalf("expected forbidden-action rejection, got %v", err)
	}
}

func TestRuntimeEvidenceLocalQualificationRejectsAuthorizationAdmissionDrift(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution := testRuntimeEvidenceLocalQualificationFixture(t)
	authorizationAdmission.AdmissionSHA256 = hashRuntimeEvidenceCollectorValue("different-authorization-admission")
	_, err := QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err == nil || !strings.Contains(err.Error(), "authorization admission does not match exact validated reconstruction") {
		t.Fatalf("expected authorization-admission rejection, got %v", err)
	}
}

func TestRuntimeEvidenceLocalQualificationRejectsExecutionOutsideAuthorizationWindow(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution := testRuntimeEvidenceLocalQualificationFixture(t)
	execution.CompletedUnix = authorization.ExpiresUnix + 1
	packet.EvaluationUnix = execution.CompletedUnix
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	execution.RuntimeEvidencePacketSHA256 = packet.PacketSHA256
	execution.AttestationSHA256 = runtimeEvidenceLocalExecutionAttestationIdentity(execution)
	_, err := QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err == nil || !strings.Contains(err.Error(), "execution time window") {
		t.Fatalf("expected authorization-window rejection, got %v", err)
	}
}

func TestRuntimeEvidenceLocalQualificationRejectsNonLocalPacket(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution := testRuntimeEvidenceLocalQualificationFixture(t)
	packet.CollectionKind = RuntimeEvidenceCollectionSyntheticFixture
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	execution.RuntimeEvidencePacketSHA256 = packet.PacketSHA256
	execution.AttestationSHA256 = runtimeEvidenceLocalExecutionAttestationIdentity(execution)
	_, err := QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err == nil || !strings.Contains(err.Error(), "not a bounded local Windows capture") {
		t.Fatalf("expected non-local packet rejection, got %v", err)
	}
}

func TestRuntimeEvidenceLocalQualificationIsDeterministicAcrossInputOrder(t *testing.T) {
	handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution := testRuntimeEvidenceLocalQualificationFixture(t)
	first, err := QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err != nil {
		t.Fatalf("first qualification: %v", err)
	}
	for left, right := 0, len(packet.Candidates)-1; left < right; left, right = left+1, right-1 {
		packet.Candidates[left], packet.Candidates[right] = packet.Candidates[right], packet.Candidates[left]
	}
	for index := range packet.Candidates {
		for left, right := 0, len(packet.Candidates[index].Observations)-1; left < right; left, right = left+1, right-1 {
			packet.Candidates[index].Observations[left], packet.Candidates[index].Observations[right] = packet.Candidates[index].Observations[right], packet.Candidates[index].Observations[left]
		}
	}
	for left, right := 0, len(execution.ObservationRequirements)-1; left < right; left, right = left+1, right-1 {
		execution.ObservationRequirements[left], execution.ObservationRequirements[right] = execution.ObservationRequirements[right], execution.ObservationRequirements[left]
	}
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	execution.RuntimeEvidencePacketSHA256 = packet.PacketSHA256
	execution.AttestationSHA256 = runtimeEvidenceLocalExecutionAttestationIdentity(execution)
	second, err := QualifyEvent142LocalRuntimeEvidence(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet, execution)
	if err != nil {
		t.Fatalf("second qualification: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}
