package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"reflect"
	"strings"
	"testing"
)

func testFutureRuntimeEvidencePacketFixture(t *testing.T) (RuntimeEvidenceHandoff, FutureRuntimeEvidencePacket) {
	t.Helper()
	bundle, canaryProposal := testRuntimeEvidenceHandoffFixture(t)
	handoff, err := BuildEvent142RuntimeEvidenceHandoff(bundle, canaryProposal)
	if err != nil {
		t.Fatalf("BuildEvent142RuntimeEvidenceHandoff: %v", err)
	}
	packet := FutureRuntimeEvidencePacket{
		SchemaVersion:                FutureRuntimeEvidencePacketSchemaVersion,
		RuntimeEvidenceHandoffSHA256: handoff.HandoffSHA256,
		EvaluationUnix:               handoff.EvaluationUnix + 60,
		CollectionKind:               RuntimeEvidenceCollectionSyntheticFixture,
		CollectorEvidenceSHA256:      testRuntimeEvidencePacketHash("collector-fixture"),
	}
	for _, request := range handoff.Candidates {
		candidate := RuntimeEvidenceCandidatePacket{
			CandidateID:             request.CandidateID,
			CandidateIdentitySHA256: request.CandidateIdentitySHA256,
			CanaryReviewSHA256:      request.CanaryReviewSHA256,
		}
		for _, requirement := range request.ObservationRequirements {
			candidate.Observations = append(candidate.Observations, RuntimeEvidenceObservation{
				Requirement:    requirement,
				Status:         RuntimeEvidenceObservationPass,
				EvidenceSHA256: testRuntimeEvidencePacketHash(request.CandidateID + ":" + requirement),
				EvidenceBytes:  4096,
				ObservedUnix:   packet.EvaluationUnix - 1,
				TTLSeconds:     3600,
				Trusted:        true,
				Complete:       true,
			})
		}
		packet.Candidates = append(packet.Candidates, candidate)
	}
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	return handoff, packet
}

func TestRuntimeEvidencePacketAdmissionAcceptsSyntheticStructureWithoutQualification(t *testing.T) {
	handoff, packet := testFutureRuntimeEvidencePacketFixture(t)
	admission, err := AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err != nil {
		t.Fatalf("AdmitEvent142FutureRuntimeEvidencePacket: %v", err)
	}
	if admission.SchemaVersion != RuntimeEvidencePacketAdmissionSchemaVersion || admission.RuntimeEvidenceHandoffSHA256 != handoff.HandoffSHA256 || admission.RuntimeEvidencePacketSHA256 != packet.PacketSHA256 {
		t.Fatalf("admission identity binding drift: %#v", admission)
	}
	if !admission.CandidateCoverageComplete || !admission.ObservationCoverageComplete || !admission.EvidenceMetadataComplete || !admission.EvidenceFresh || !admission.EvidenceTrusted || !admission.AllObservationsPass {
		t.Fatalf("structural admission coverage drift: %#v", admission)
	}
	if admission.LocalRuntimeCaptureDeclared || admission.LocalRuntimeCaptureVerified || admission.CollectorAuthorizationVerified || admission.RealRuntimeQualificationEstablished || admission.SyntheticCapacityQualificationClaimed {
		t.Fatalf("synthetic structural fixture gained runtime qualification: %#v", admission)
	}
	if !admission.ProposalOnly || admission.RuntimeActionAuthorized || admission.FilesystemWriteAuthorized || admission.FormalProfileWriteAuthorized || admission.ModActivationAuthorized || admission.LOOTExecutionAuthorized || admission.LoadOrderApplyAuthorized || admission.AutomaticReplacementAuthorized || admission.AutomaticDeletionAuthorized || admission.RuntimeSupervisorIntegrationAuthorized || admission.ProductionScopeIncluded {
		t.Fatalf("admission opened runtime or production authority: %#v", admission)
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != runtimeEvidencePacketAdmissionIdentity(admission) {
		t.Fatalf("admission identity drift: %q", admission.AdmissionSHA256)
	}
}

func TestRuntimeEvidencePacketAdmissionRejectsHandoffIdentityDrift(t *testing.T) {
	handoff, packet := testFutureRuntimeEvidencePacketFixture(t)
	handoff.HandoffSHA256 = strings.Repeat("A", 64)
	_, err := AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err == nil || !strings.Contains(err.Error(), "handoff_sha256 identity drift") {
		t.Fatalf("expected handoff identity rejection, got %v", err)
	}
}

func TestRuntimeEvidencePacketAdmissionRejectsPacketBindingDrift(t *testing.T) {
	handoff, packet := testFutureRuntimeEvidencePacketFixture(t)
	packet.RuntimeEvidenceHandoffSHA256 = strings.Repeat("B", 64)
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	_, err := AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err == nil || !strings.Contains(err.Error(), "handoff binding drift") {
		t.Fatalf("expected packet-to-handoff binding rejection, got %v", err)
	}
}

func TestRuntimeEvidencePacketAdmissionRejectsCandidateCoverageDrift(t *testing.T) {
	handoff, packet := testFutureRuntimeEvidencePacketFixture(t)
	packet.Candidates = packet.Candidates[:len(packet.Candidates)-1]
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	_, err := AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err == nil || !strings.Contains(err.Error(), "candidate coverage mismatch") {
		t.Fatalf("expected candidate coverage rejection, got %v", err)
	}
}

func TestRuntimeEvidencePacketAdmissionRejectsObservationCoverageDrift(t *testing.T) {
	handoff, packet := testFutureRuntimeEvidencePacketFixture(t)
	packet.Candidates[0].Observations = packet.Candidates[0].Observations[:len(packet.Candidates[0].Observations)-1]
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	_, err := AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err == nil || !strings.Contains(err.Error(), "observation coverage mismatch") {
		t.Fatalf("expected observation coverage rejection, got %v", err)
	}
}

func TestRuntimeEvidencePacketAdmissionRejectsStaleObservation(t *testing.T) {
	handoff, packet := testFutureRuntimeEvidencePacketFixture(t)
	packet.Candidates[0].Observations[0].ObservedUnix = 1
	packet.Candidates[0].Observations[0].TTLSeconds = 1
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	_, err := AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err == nil || !strings.Contains(err.Error(), "observation evidence is stale") {
		t.Fatalf("expected stale-observation rejection, got %v", err)
	}
}

func TestRuntimeEvidencePacketAdmissionPreservesFailedObservationWithoutQualification(t *testing.T) {
	handoff, packet := testFutureRuntimeEvidencePacketFixture(t)
	packet.Candidates[0].Observations[0].Status = RuntimeEvidenceObservationFail
	packet.PacketSHA256 = futureRuntimeEvidencePacketIdentity(packet)
	admission, err := AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err != nil {
		t.Fatalf("AdmitEvent142FutureRuntimeEvidencePacket: %v", err)
	}
	if admission.AllObservationsPass || admission.RealRuntimeQualificationEstablished || admission.RuntimeActionAuthorized {
		t.Fatalf("failed observation was converted into qualification: %#v", admission)
	}
}

func TestRuntimeEvidencePacketAdmissionIsDeterministicAcrossInputOrder(t *testing.T) {
	handoff, packet := testFutureRuntimeEvidencePacketFixture(t)
	first, err := AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err != nil {
		t.Fatalf("first admission: %v", err)
	}
	for left, right := 0, len(packet.Candidates)-1; left < right; left, right = left+1, right-1 {
		packet.Candidates[left], packet.Candidates[right] = packet.Candidates[right], packet.Candidates[left]
	}
	for index := range packet.Candidates {
		for left, right := 0, len(packet.Candidates[index].Observations)-1; left < right; left, right = left+1, right-1 {
			packet.Candidates[index].Observations[left], packet.Candidates[index].Observations[right] = packet.Candidates[index].Observations[right], packet.Candidates[index].Observations[left]
		}
	}
	second, err := AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err != nil {
		t.Fatalf("second admission: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func testRuntimeEvidencePacketHash(value string) string {
	sum := sha256.Sum256([]byte(value))
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
