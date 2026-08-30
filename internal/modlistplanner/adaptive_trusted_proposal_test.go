package modlistplanner

import (
	"strings"
	"testing"
)

func TestAdaptiveTrustedProposalEnvelopeRequiresIndependentAdmissionTrust(t *testing.T) {
	profile, catalog, request, evidence, proposal, policy := adaptiveAdmissionTrustFixtureInputs(t)

	if _, err := BuildAdaptiveTrustedProposalEnvelope(AdaptiveAdmissionEvidenceTrustBinding{}, profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix); err == nil {
		t.Fatal("plain adaptive proposal was admitted without an independently validated evidence-trust binding")
	}

	binding, err := BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix, policy, adaptiveAdmissionTrustAttestations(t, catalog, evidence, policy))
	if err != nil {
		t.Fatal(err)
	}
	envelope, err := BuildAdaptiveTrustedProposalEnvelope(binding, profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateAdaptiveTrustedProposalEnvelope(envelope, binding, profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix); err != nil {
		t.Fatal(err)
	}
	if !envelope.DevelopmentOnly || !envelope.ProposalOnly || !envelope.ReadOnly || envelope.RuntimeActionAuthorized || envelope.RuntimeCaptureAuthorized || envelope.GameOrMO2AccessAuthorized || envelope.FilesystemMutationAuthorized || envelope.CapacityConsumptionAuthorized || envelope.Event182Authorized || envelope.ProductionMergeAuthorized || envelope.PublicReleaseAuthorized || envelope.SourcePromotionAuthorized {
		t.Fatalf("trusted proposal envelope widened authority: %#v", envelope)
	}
}

func TestAdaptiveTrustedProposalEnvelopeRejectsRehashedCallerEvidence(t *testing.T) {
	profile, catalog, request, evidence, proposal, policy := adaptiveAdmissionTrustFixtureInputs(t)
	binding, err := BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix, policy, adaptiveAdmissionTrustAttestations(t, catalog, evidence, policy))
	if err != nil {
		t.Fatal(err)
	}
	envelope, err := BuildAdaptiveTrustedProposalEnvelope(binding, profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}

	evidence[0].MaintenanceEvidenceSHA256 = strings.Repeat("9", 64)
	changed, err := PlanAdaptive(profile, catalog, request, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateAdaptiveTrustedProposalEnvelope(envelope, binding, profile, catalog, request, evidence, changed, adaptiveAdmissionTrustEvaluationUnix); err == nil {
		t.Fatal("trusted proposal envelope admitted rehashed caller evidence")
	}
}

func TestAdaptiveTrustedProposalEnvelopeRejectsAuthorityDrift(t *testing.T) {
	profile, catalog, request, evidence, proposal, policy := adaptiveAdmissionTrustFixtureInputs(t)
	binding, err := BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix, policy, adaptiveAdmissionTrustAttestations(t, catalog, evidence, policy))
	if err != nil {
		t.Fatal(err)
	}
	envelope, err := BuildAdaptiveTrustedProposalEnvelope(binding, profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	envelope.RuntimeActionAuthorized = true
	envelope.EnvelopeSHA256 = adaptiveTrustedProposalEnvelopeIdentity(envelope)
	if err := ValidateAdaptiveTrustedProposalEnvelope(envelope, binding, profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix); err == nil {
		t.Fatal("authority drift was admitted after rehash")
	}
}
