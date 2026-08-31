package acquisitionmanifest

import (
	"strings"
	"testing"
)

func TestAdaptiveSelectionTrustedManifestRequiresIndependentFileSelectionTrust(t *testing.T) {
	inputs := newAdaptiveSelectionTrustedManifestInputs(t, adaptiveTrustedManifestEvaluationUnix, adaptiveTrustedManifestEvaluationUnix)
	result, err := BuildAdaptiveSelectionTrustedManifest(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateAdaptiveSelectionTrustedManifest(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.SchemaVersion != AdaptiveSelectionTrustedManifestSchemaVersion ||
		result.AdaptiveManifestBindingSHA256 != inputs.Manifest.BindingSHA256 ||
		result.FileSelectionEvidenceTrustBindingSHA256 != inputs.FileSelectionEvidenceTrust.BindingSHA256 ||
		result.ProposalDocumentSHA256 != inputs.Manifest.LegacyProposalDocumentSHA256 ||
		result.SelectionDocumentSHA256 != inputs.Manifest.SelectionDocumentSHA256 ||
		result.AcquisitionManifestSHA256 != inputs.Manifest.AcquisitionManifestSHA256 ||
		result.EvaluationUnix != adaptiveTrustedManifestEvaluationUnix ||
		result.BindingSHA256 == "" || !result.DevelopmentOnly || !result.ProposalOnly || !result.ReadOnly ||
		adaptiveSelectionTrustedManifestAuthorityOpen(result) {
		t.Fatalf("adaptive selection-trusted manifest identity or safety drifted: %#v", result)
	}

	missing := inputs
	missing.FileSelectionEvidenceTrust = AcquisitionFileSelectionEvidenceTrustBinding{}
	if _, err := BuildAdaptiveSelectionTrustedManifest(missing); err == nil {
		t.Fatal("adaptive manifest admitted without independent file-selection trust")
	}
}

func TestAdaptiveSelectionTrustedManifestRejectsSelectionTrustEvaluationReplay(t *testing.T) {
	inputs := newAdaptiveSelectionTrustedManifestInputs(t, adaptiveTrustedManifestEvaluationUnix, adaptiveTrustedManifestEvaluationUnix-1)
	if _, err := BuildAdaptiveSelectionTrustedManifest(inputs); err == nil {
		t.Fatal("stale-but-valid file-selection trust replay was admitted")
	}
}

func TestAdaptiveSelectionTrustedManifestRejectsAuthorityWidenedSelectionTrust(t *testing.T) {
	inputs := newAdaptiveSelectionTrustedManifestInputs(t, adaptiveTrustedManifestEvaluationUnix, adaptiveTrustedManifestEvaluationUnix)
	inputs.FileSelectionEvidenceTrust.DownloadAuthorized = true
	if _, err := BuildAdaptiveSelectionTrustedManifest(inputs); err == nil {
		t.Fatal("authority-widened file-selection trust was admitted")
	}
}

func TestAdaptiveSelectionTrustedManifestRejectsWrapperAuthorityDrift(t *testing.T) {
	inputs := newAdaptiveSelectionTrustedManifestInputs(t, adaptiveTrustedManifestEvaluationUnix, adaptiveTrustedManifestEvaluationUnix)
	result, err := BuildAdaptiveSelectionTrustedManifest(inputs)
	if err != nil {
		t.Fatal(err)
	}
	result.Event182Authorized = true
	if err := ValidateAdaptiveSelectionTrustedManifest(result, inputs); err == nil {
		t.Fatal("authority-widened adaptive selection-trusted manifest validated")
	}
}

func newAdaptiveSelectionTrustedManifestInputs(t *testing.T, manifestEvaluationUnix, selectionTrustEvaluationUnix int64) AdaptiveSelectionTrustedManifestInputs {
	t.Helper()
	fixture := newAdaptiveTrustedManifestFixture(t)
	manifest, err := BuildAdaptiveTrustedManifest(
		fixture.admission,
		fixture.envelope,
		fixture.binding,
		fixture.profile,
		fixture.catalog,
		fixture.request,
		fixture.evidence,
		fixture.proposal,
		manifestEvaluationUnix,
		fixture.proposalBytes,
		fixture.selectionBytes,
	)
	if err != nil {
		t.Fatal(err)
	}
	policy, err := SealAcquisitionFileSelectionEvidenceTrustPolicy(AcquisitionFileSelectionEvidenceTrustPolicy{
		SchemaVersion:         AcquisitionFileSelectionEvidenceTrustPolicySchemaVersion,
		TrustRootSHA256:       strings.Repeat("1", 64),
		TrustedProducerSHA256: []string{strings.Repeat("2", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("3", 64)},
		MaximumTTLSeconds:     500,
	})
	if err != nil {
		t.Fatal(err)
	}
	attestations := acquisitionSelectionTrustAttestations(t, fixture.selectionBytes, policy)
	selectionTrust, err := BuildAcquisitionFileSelectionEvidenceTrustBinding(
		fixture.proposalBytes,
		fixture.selectionBytes,
		manifest.Manifest,
		selectionTrustEvaluationUnix,
		policy,
		attestations,
	)
	if err != nil {
		t.Fatal(err)
	}
	return AdaptiveSelectionTrustedManifestInputs{
		Manifest:                   manifest,
		Admission:                  fixture.admission,
		Envelope:                   fixture.envelope,
		AdaptiveEvidenceTrust:      fixture.binding,
		HardwareProfile:            fixture.profile,
		Catalog:                    fixture.catalog,
		AdaptiveRequest:            fixture.request,
		AdaptiveEvidence:           fixture.evidence,
		AdaptiveProposal:           fixture.proposal,
		FileSelectionEvidenceTrust: selectionTrust,
		EvaluationUnix:             manifestEvaluationUnix,
		ProposalBytes:              fixture.proposalBytes,
		SelectionBytes:             fixture.selectionBytes,
	}
}
