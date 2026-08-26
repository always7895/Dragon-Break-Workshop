package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func testRuntimeEvidenceCollectorProvenanceFixture(t *testing.T) (RuntimeEvidenceHandoff, RuntimeEvidenceCollectorProvenance) {
	t.Helper()
	handoff, _ := testFutureRuntimeEvidencePacketFixture(t)
	requirementSet := make(map[string]struct{})
	for _, candidate := range handoff.Candidates {
		for _, requirement := range candidate.ObservationRequirements {
			requirementSet[requirement] = struct{}{}
		}
	}
	requirements := make([]string, 0, len(requirementSet))
	for requirement := range requirementSet {
		requirements = append(requirements, requirement)
	}
	provenance := RuntimeEvidenceCollectorProvenance{
		SchemaVersion:                     RuntimeEvidenceCollectorContractSchemaVersion,
		RuntimeEvidenceHandoffSHA256:      handoff.HandoffSHA256,
		CollectorID:                       "event142_collector_v1",
		Platform:                          RuntimeEvidenceCollectorPlatformWindowsAMD64,
		CollectionMode:                    RuntimeEvidenceCollectorModeManualFutureGate,
		CollectorSourceSHA256:             testRuntimeEvidencePacketHash("collector-source"),
		CollectorBinarySHA256:             testRuntimeEvidencePacketHash("collector-binary"),
		BuildRecipeSHA256:                 testRuntimeEvidencePacketHash("collector-build-recipe"),
		ReviewEvidenceSHA256:              testRuntimeEvidencePacketHash("collector-review"),
		ReproducibleBuild:                 true,
		Reviewed:                          true,
		ObservationRequirements:           requirements,
		FutureLocalWindowsCaptureRequired: true,
		CaptureAuthorizationRequired:      true,
	}
	provenance.ProvenanceSHA256 = runtimeEvidenceCollectorProvenanceIdentity(provenance)
	return handoff, provenance
}

func TestRuntimeEvidenceCollectorContractAcceptsExecutionNeutralProvenance(t *testing.T) {
	handoff, provenance := testRuntimeEvidenceCollectorProvenanceFixture(t)
	admission, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err != nil {
		t.Fatalf("AdmitEvent142RuntimeEvidenceCollectorContract: %v", err)
	}
	if admission.SchemaVersion != RuntimeEvidenceCollectorAdmissionSchemaVersion || admission.RuntimeEvidenceHandoffSHA256 != handoff.HandoffSHA256 || admission.CollectorProvenanceSHA256 != provenance.ProvenanceSHA256 {
		t.Fatalf("collector admission identity binding drift: %#v", admission)
	}
	if !admission.ProvenanceVerified || !admission.ReproducibleBuildVerified || !admission.ReviewVerified || !admission.ObservationCoverageComplete || !admission.FutureLocalWindowsCaptureRequired || !admission.CaptureAuthorizationRequired {
		t.Fatalf("collector admission coverage drift: %#v", admission)
	}
	if admission.CaptureAuthorized || admission.GameOrMO2ReadAuthorized || admission.FilesystemWriteAuthorized || admission.ProviderCallsAuthorized || admission.NetworkCallsAuthorized || admission.ProcessTerminationAuthorized || admission.RuntimeActionAuthorized || admission.FormalProfileWriteAuthorized || admission.ModActivationAuthorized || admission.LOOTExecutionAuthorized || admission.LoadOrderApplyAuthorized || admission.AutomaticReplacementAuthorized || admission.AutomaticDeletionAuthorized || admission.RuntimeSupervisorIntegrationAuthorized || admission.CloudAutomaticInvocationAuthorized || admission.RealRuntimeQualificationEstablished || admission.RealRuntimeCapacityClaimed || admission.ProductionScopeIncluded {
		t.Fatalf("collector contract opened runtime or production authority: %#v", admission)
	}
	if !admission.ProposalOnly || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != runtimeEvidenceCollectorAdmissionIdentity(admission) {
		t.Fatalf("collector admission identity or proposal boundary drift: %#v", admission)
	}
}

func TestRuntimeEvidenceCollectorContractRejectsHandoffBindingDrift(t *testing.T) {
	handoff, provenance := testRuntimeEvidenceCollectorProvenanceFixture(t)
	provenance.RuntimeEvidenceHandoffSHA256 = strings.Repeat("A", 64)
	provenance.ProvenanceSHA256 = runtimeEvidenceCollectorProvenanceIdentity(provenance)
	_, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err == nil || !strings.Contains(err.Error(), "handoff binding drift") {
		t.Fatalf("expected handoff binding rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCollectorContractRejectsObservationCoverageDrift(t *testing.T) {
	handoff, provenance := testRuntimeEvidenceCollectorProvenanceFixture(t)
	provenance.ObservationRequirements = provenance.ObservationRequirements[:len(provenance.ObservationRequirements)-1]
	provenance.ProvenanceSHA256 = runtimeEvidenceCollectorProvenanceIdentity(provenance)
	_, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err == nil || !strings.Contains(err.Error(), "observation coverage mismatch") {
		t.Fatalf("expected observation coverage rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCollectorContractRejectsUnauthorizedCapabilityRequest(t *testing.T) {
	handoff, provenance := testRuntimeEvidenceCollectorProvenanceFixture(t)
	provenance.NetworkCallsRequired = true
	provenance.ProvenanceSHA256 = runtimeEvidenceCollectorProvenanceIdentity(provenance)
	_, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err == nil || !strings.Contains(err.Error(), "unauthorized runtime") {
		t.Fatalf("expected unauthorized capability rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCollectorContractRejectsCaptureAuthorizationBypass(t *testing.T) {
	handoff, provenance := testRuntimeEvidenceCollectorProvenanceFixture(t)
	provenance.CaptureAuthorizationRequired = false
	provenance.ProvenanceSHA256 = runtimeEvidenceCollectorProvenanceIdentity(provenance)
	_, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err == nil || !strings.Contains(err.Error(), "separately gated") {
		t.Fatalf("expected separate-capture-gate rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCollectorContractRejectsUnreviewedOrNonreproducibleProvenance(t *testing.T) {
	handoff, provenance := testRuntimeEvidenceCollectorProvenanceFixture(t)
	provenance.Reviewed = false
	provenance.ProvenanceSHA256 = runtimeEvidenceCollectorProvenanceIdentity(provenance)
	_, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err == nil || !strings.Contains(err.Error(), "reproducibly built and reviewed") {
		t.Fatalf("expected review rejection, got %v", err)
	}

	_, provenance = testRuntimeEvidenceCollectorProvenanceFixture(t)
	provenance.ReproducibleBuild = false
	provenance.ProvenanceSHA256 = runtimeEvidenceCollectorProvenanceIdentity(provenance)
	_, err = AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err == nil || !strings.Contains(err.Error(), "reproducibly built and reviewed") {
		t.Fatalf("expected reproducibility rejection, got %v", err)
	}
}

func TestRuntimeEvidenceCollectorContractIsDeterministicAcrossInputOrder(t *testing.T) {
	handoff, provenance := testRuntimeEvidenceCollectorProvenanceFixture(t)
	first, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err != nil {
		t.Fatalf("first collector admission: %v", err)
	}
	for left, right := 0, len(provenance.ObservationRequirements)-1; left < right; left, right = left+1, right-1 {
		provenance.ObservationRequirements[left], provenance.ObservationRequirements[right] = provenance.ObservationRequirements[right], provenance.ObservationRequirements[left]
	}
	second, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err != nil {
		t.Fatalf("second collector admission: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("collector admission input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}
