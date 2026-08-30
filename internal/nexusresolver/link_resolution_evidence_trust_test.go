package nexusresolver

import (
	"bytes"
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/proposalpipeline"
)

const (
	nexusLinkResolutionManifestEvaluationUnix int64 = 1000
	nexusLinkResolutionTrustEvaluationUnix    int64 = 2000
)

type nexusLinkResolutionTrustFixtureValues struct {
	proposalBytes   []byte
	selectionBytes  []byte
	manifestBytes   []byte
	resolutionBytes []byte
	manifestTrust   acquisitionmanifest.AcquisitionFileSelectionEvidenceTrustBinding
	policy          NexusLinkResolutionEvidenceTrustPolicy
	result          Result
}

func TestNexusLinkResolutionTrustRejectsSelfAssertedReceiptWithoutAttestations(t *testing.T) {
	fixture := nexusLinkResolutionTrustFixture(t)
	_, err := BuildNexusLinkResolutionEvidenceTrustBinding(fixture.proposalBytes, fixture.selectionBytes, fixture.manifestBytes, fixture.resolutionBytes, fixture.manifestTrust, nexusLinkResolutionManifestEvaluationUnix, nexusLinkResolutionTrustEvaluationUnix, fixture.policy, nil)
	if err == nil || !strings.Contains(err.Error(), "coverage is not exact") {
		t.Fatalf("expected self-asserted receipt without evidence to fail, got %v", err)
	}
}

func TestNexusLinkResolutionTrustAcceptsExactIndependentCoverage(t *testing.T) {
	fixture := nexusLinkResolutionTrustFixture(t)
	attestations := nexusLinkResolutionTrustAttestations(t, fixture.result, fixture.policy)
	binding, err := BuildNexusLinkResolutionEvidenceTrustBinding(fixture.proposalBytes, fixture.selectionBytes, fixture.manifestBytes, fixture.resolutionBytes, fixture.manifestTrust, nexusLinkResolutionManifestEvaluationUnix, nexusLinkResolutionTrustEvaluationUnix, fixture.policy, attestations)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateNexusLinkResolutionEvidenceTrustBinding(binding, fixture.proposalBytes, fixture.selectionBytes, fixture.manifestBytes, fixture.resolutionBytes, fixture.manifestTrust, nexusLinkResolutionManifestEvaluationUnix, nexusLinkResolutionTrustEvaluationUnix); err != nil {
		t.Fatal(err)
	}
	if len(binding.Attestations) != 2 || binding.AcquisitionManifestTrustBindingSHA256 != fixture.manifestTrust.BindingSHA256 || binding.LinkResolutionDocumentSHA256 == "" || binding.LinkResolutionSemanticSHA256 == "" {
		t.Fatalf("link resolution trust coverage or identity drifted: %#v", binding)
	}
	if !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.ProviderCallsAuthorized || binding.DownloadAuthorized || binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized {
		t.Fatalf("link resolution trust widened authority: %#v", binding)
	}
}

func TestNexusLinkResolutionTrustRejectsRehashedCallerClaim(t *testing.T) {
	fixture := nexusLinkResolutionTrustFixture(t)
	binding, err := BuildNexusLinkResolutionEvidenceTrustBinding(fixture.proposalBytes, fixture.selectionBytes, fixture.manifestBytes, fixture.resolutionBytes, fixture.manifestTrust, nexusLinkResolutionManifestEvaluationUnix, nexusLinkResolutionTrustEvaluationUnix, fixture.policy, nexusLinkResolutionTrustAttestations(t, fixture.result, fixture.policy))
	if err != nil {
		t.Fatal(err)
	}
	changedBytes := bytes.Replace(fixture.resolutionBytes, []byte(strings.Repeat("A", 64)), []byte(strings.Repeat("C", 64)), 1)
	var changed Result
	if err := decodeStrict("link resolution receipt", changedBytes, &changed); err != nil {
		t.Fatalf("historical decoder unexpectedly rejected rehashed caller claim: %v", err)
	}
	if err := ValidateNexusLinkResolutionEvidenceTrustBinding(binding, fixture.proposalBytes, fixture.selectionBytes, fixture.manifestBytes, changedBytes, fixture.manifestTrust, nexusLinkResolutionManifestEvaluationUnix, nexusLinkResolutionTrustEvaluationUnix); err == nil {
		t.Fatal("original independent binding admitted a rehashed caller claim")
	}
}

func TestNexusLinkResolutionTrustRejectsDuplicateJSONAcceptedHistorically(t *testing.T) {
	fixture := nexusLinkResolutionTrustFixture(t)
	ambiguous := bytes.Replace(fixture.resolutionBytes, []byte(`"provider_calls_made":true`), []byte(`"provider_calls_made":false,"provider_calls_made":true`), 1)
	var historical Result
	if err := decodeStrict("link resolution receipt", ambiguous, &historical); err != nil {
		t.Fatalf("historical decoder did not demonstrate duplicate-key ambiguity: %v", err)
	}
	_, err := BuildNexusLinkResolutionEvidenceTrustBinding(fixture.proposalBytes, fixture.selectionBytes, fixture.manifestBytes, ambiguous, fixture.manifestTrust, nexusLinkResolutionManifestEvaluationUnix, nexusLinkResolutionTrustEvaluationUnix, fixture.policy, nil)
	if err == nil || !strings.Contains(err.Error(), "duplicate JSON object key") {
		t.Fatalf("expected duplicate-key rejection, got %v", err)
	}
}

func TestNexusLinkResolutionTrustRequiresTrustedAcquisitionBinding(t *testing.T) {
	fixture := nexusLinkResolutionTrustFixture(t)
	broken := fixture.manifestTrust
	broken.BindingSHA256 = strings.Repeat("F", 64)
	_, err := BuildNexusLinkResolutionEvidenceTrustBinding(fixture.proposalBytes, fixture.selectionBytes, fixture.manifestBytes, fixture.resolutionBytes, broken, nexusLinkResolutionManifestEvaluationUnix, nexusLinkResolutionTrustEvaluationUnix, fixture.policy, nil)
	if err == nil || !strings.Contains(err.Error(), "acquisition manifest trust prerequisite") {
		t.Fatalf("expected acquisition trust prerequisite rejection, got %v", err)
	}
}

func TestNexusLinkResolutionTrustRejectsProducerReviewerOverlap(t *testing.T) {
	_, err := SealNexusLinkResolutionEvidenceTrustPolicy(NexusLinkResolutionEvidenceTrustPolicy{SchemaVersion: NexusLinkResolutionEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("1", 64), TrustedProducerSHA256: []string{strings.Repeat("2", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("2", 64)}, MaximumTTLSeconds: 500})
	if err == nil || !strings.Contains(err.Error(), "must be independent") {
		t.Fatalf("expected producer/reviewer overlap rejection, got %v", err)
	}
}

func nexusLinkResolutionTrustFixture(t *testing.T) nexusLinkResolutionTrustFixtureValues {
	t.Helper()
	proposalBytes := nexusLinkResolutionTrustJSON(t, proposalpipeline.Result{SchemaVersion: proposalpipeline.SchemaVersion, Proposal: modlistplanner.Proposal{SchemaVersion: modlistplanner.ProposalSchemaVersion, Selected: []modlistplanner.SelectedMod{{ID: "nexus:skyrimspecialedition:2", Name: "Second", PluginClass: modlistplanner.PluginLight}, {ID: "nexus:skyrimspecialedition:1", Name: "First", PluginClass: modlistplanner.PluginFull}}, ProposalOnly: true}, ProposalOnly: true})
	selection := acquisitionmanifest.SelectionSet{SchemaVersion: acquisitionmanifest.SelectionSchemaVersion, GameDomain: "skyrimspecialedition", Records: []acquisitionmanifest.SelectionRecord{{GameScopedID: 2, FileID: 202, FileName: "two.zip", Version: "2.0", ReviewComplete: true}, {GameScopedID: 1, FileID: 101, FileName: "one.zip", Version: "1.0", ReviewComplete: true}}}
	selectionBytes := nexusLinkResolutionTrustJSON(t, selection)
	manifest, err := acquisitionmanifest.Build(proposalBytes, selectionBytes)
	if err != nil {
		t.Fatal(err)
	}
	manifestBytes := nexusLinkResolutionTrustJSON(t, manifest)
	manifestPolicy, err := acquisitionmanifest.SealAcquisitionFileSelectionEvidenceTrustPolicy(acquisitionmanifest.AcquisitionFileSelectionEvidenceTrustPolicy{SchemaVersion: acquisitionmanifest.AcquisitionFileSelectionEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("4", 64), TrustedProducerSHA256: []string{strings.Repeat("5", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("6", 64)}, MaximumTTLSeconds: 500})
	if err != nil {
		t.Fatal(err)
	}
	records := append([]acquisitionmanifest.SelectionRecord(nil), selection.Records...)
	if records[0].GameScopedID > records[1].GameScopedID {
		records[0], records[1] = records[1], records[0]
	}
	manifestAttestations := make([]acquisitionmanifest.AcquisitionFileSelectionEvidenceAttestation, 0, len(records))
	for _, record := range records {
		sealed, err := acquisitionmanifest.SealAcquisitionFileSelectionEvidenceAttestation(manifestPolicy, acquisitionmanifest.AcquisitionFileSelectionEvidenceAttestation{SubjectType: acquisitionmanifest.AcquisitionFileSelectionClaimSubject, GameScopedID: record.GameScopedID, ClaimSHA256: hashNexusLinkResolutionTrustValue(record), ProducerSHA256: strings.Repeat("5", 64), ReviewerSHA256: strings.Repeat("6", 64), CompletedUnix: 800, ReviewedUnix: 900, ExpiresUnix: 1100, IndependentReview: true})
		if err != nil {
			t.Fatal(err)
		}
		manifestAttestations = append(manifestAttestations, sealed)
	}
	manifestTrust, err := acquisitionmanifest.BuildAcquisitionFileSelectionEvidenceTrustBinding(proposalBytes, selectionBytes, manifest, nexusLinkResolutionManifestEvaluationUnix, manifestPolicy, manifestAttestations)
	if err != nil {
		t.Fatal(err)
	}
	result := Result{SchemaVersion: SchemaVersion, Provider: acquisitionmanifest.ProviderNexus, GameDomain: "skyrimspecialedition", AcquisitionManifestSHA256: sha256NexusLinkResolutionTrustBytes(manifestBytes), Entries: []Entry{{CandidateID: "nexus:skyrimspecialedition:2", GameScopedID: 2, FileID: 202, LinkCount: 1, LinkSetSHA256: strings.Repeat("B", 64)}, {CandidateID: "nexus:skyrimspecialedition:1", GameScopedID: 1, FileID: 101, LinkCount: 2, LinkSetSHA256: strings.Repeat("A", 64)}}, ProposalOnly: true, ProviderCallsMade: true, EphemeralLinksResolved: true}
	resolutionBytes := nexusLinkResolutionTrustJSON(t, result)
	policy, err := SealNexusLinkResolutionEvidenceTrustPolicy(NexusLinkResolutionEvidenceTrustPolicy{SchemaVersion: NexusLinkResolutionEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("1", 64), TrustedProducerSHA256: []string{strings.Repeat("2", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("3", 64)}, MaximumTTLSeconds: 500})
	if err != nil {
		t.Fatal(err)
	}
	return nexusLinkResolutionTrustFixtureValues{proposalBytes: proposalBytes, selectionBytes: selectionBytes, manifestBytes: manifestBytes, resolutionBytes: resolutionBytes, manifestTrust: manifestTrust, policy: policy, result: result}
}

func nexusLinkResolutionTrustAttestations(t *testing.T, result Result, policy NexusLinkResolutionEvidenceTrustPolicy) []NexusLinkResolutionEvidenceAttestation {
	t.Helper()
	subjects := nexusLinkResolutionTrustSubjects(result)
	attestations := make([]NexusLinkResolutionEvidenceAttestation, 0, len(subjects))
	for _, subject := range subjects {
		sealed, err := SealNexusLinkResolutionEvidenceAttestation(policy, NexusLinkResolutionEvidenceAttestation{SubjectType: NexusLinkResolutionClaimSubject, CandidateID: subject.CandidateID, ClaimSHA256: subject.ClaimSHA256, ProducerSHA256: strings.Repeat("2", 64), ReviewerSHA256: strings.Repeat("3", 64), CompletedUnix: 1500, ReviewedUnix: 1800, ExpiresUnix: 2100, IndependentReview: true})
		if err != nil {
			t.Fatal(err)
		}
		attestations = append(attestations, sealed)
	}
	return attestations
}

func nexusLinkResolutionTrustJSON(t *testing.T, value any) []byte {
	t.Helper()
	raw, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}
