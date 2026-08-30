package acquisitionmanifest

import (
	"bytes"
	"encoding/json"
	"reflect"
	"strings"
	"testing"
)

const acquisitionSelectionTrustEvaluationUnix int64 = 1000

func TestAcquisitionFileSelectionTrustRejectsHistoricalSelfAssertionsWithoutAttestations(t *testing.T) {
	proposalBytes, selectionBytes, result, policy := acquisitionSelectionTrustFixture(t)
	_, err := BuildAcquisitionFileSelectionEvidenceTrustBinding(proposalBytes, selectionBytes, result, acquisitionSelectionTrustEvaluationUnix, policy, nil)
	if err == nil || !strings.Contains(err.Error(), "coverage is not exact") {
		t.Fatalf("expected missing independent attestations to fail, got %v", err)
	}
}

func TestAcquisitionFileSelectionTrustAcceptsExactIndependentCoverage(t *testing.T) {
	proposalBytes, selectionBytes, result, policy := acquisitionSelectionTrustFixture(t)
	attestations := acquisitionSelectionTrustAttestations(t, selectionBytes, policy)
	binding, err := BuildAcquisitionFileSelectionEvidenceTrustBinding(proposalBytes, selectionBytes, result, acquisitionSelectionTrustEvaluationUnix, policy, attestations)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateAcquisitionFileSelectionEvidenceTrustBinding(binding, proposalBytes, selectionBytes, result, acquisitionSelectionTrustEvaluationUnix); err != nil {
		t.Fatal(err)
	}
	if len(binding.Attestations) != 2 || binding.ProposalDocumentSHA256 == "" || binding.SelectionDocumentSHA256 == "" || binding.AcquisitionManifestSHA256 == "" {
		t.Fatalf("file selection binding coverage or identity drifted: %#v", binding)
	}
	if !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.ProviderCallsAuthorized || binding.DownloadAuthorized || binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized {
		t.Fatalf("file selection binding widened authority: %#v", binding)
	}
}

func TestAcquisitionFileSelectionTrustRejectsChangedCallerSelection(t *testing.T) {
	proposalBytes, selectionBytes, result, policy := acquisitionSelectionTrustFixture(t)
	binding, err := BuildAcquisitionFileSelectionEvidenceTrustBinding(proposalBytes, selectionBytes, result, acquisitionSelectionTrustEvaluationUnix, policy, acquisitionSelectionTrustAttestations(t, selectionBytes, policy))
	if err != nil {
		t.Fatal(err)
	}
	changedBytes := bytes.Replace(selectionBytes, []byte(`"file_id":1001`), []byte(`"file_id":1002`), 1)
	changed, err := Build(proposalBytes, changedBytes)
	if err != nil {
		t.Fatalf("historical manifest unexpectedly rejected changed caller selection: %v", err)
	}
	if reflect.DeepEqual(changed, result) {
		t.Fatal("changed caller selection did not affect acquisition manifest")
	}
	if err := ValidateAcquisitionFileSelectionEvidenceTrustBinding(binding, proposalBytes, changedBytes, changed, acquisitionSelectionTrustEvaluationUnix); err == nil {
		t.Fatal("original independent binding admitted changed caller selection")
	}
}

func TestAcquisitionFileSelectionTrustRejectsDuplicateJSONAcceptedHistorically(t *testing.T) {
	proposalBytes, selectionBytes, _, policy := acquisitionSelectionTrustFixture(t)
	ambiguous := bytes.Replace(selectionBytes, []byte(`"review_complete":true`), []byte(`"review_complete":false,"review_complete":true`), 1)
	historical, err := Build(proposalBytes, ambiguous)
	if err != nil {
		t.Fatalf("historical manifest did not demonstrate duplicate-key ambiguity: %v", err)
	}
	_, err = BuildAcquisitionFileSelectionEvidenceTrustBinding(proposalBytes, ambiguous, historical, acquisitionSelectionTrustEvaluationUnix, policy, nil)
	if err == nil || !strings.Contains(err.Error(), "duplicate JSON object key") {
		t.Fatalf("expected duplicate-key rejection, got %v", err)
	}
}

func TestAcquisitionFileSelectionTrustRejectsProducerReviewerOverlap(t *testing.T) {
	_, err := SealAcquisitionFileSelectionEvidenceTrustPolicy(AcquisitionFileSelectionEvidenceTrustPolicy{SchemaVersion: AcquisitionFileSelectionEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("1", 64), TrustedProducerSHA256: []string{strings.Repeat("2", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("2", 64)}, MaximumTTLSeconds: 500})
	if err == nil || !strings.Contains(err.Error(), "must be independent") {
		t.Fatalf("expected producer/reviewer overlap rejection, got %v", err)
	}
}

func acquisitionSelectionTrustFixture(t *testing.T) ([]byte, []byte, Result, AcquisitionFileSelectionEvidenceTrustPolicy) {
	t.Helper()
	proposalBytes := mustJSON(t, proposalFixture())
	selectionBytes := mustJSON(t, SelectionSet{SchemaVersion: SelectionSchemaVersion, GameDomain: "skyrimspecialedition", Records: []SelectionRecord{{GameScopedID: 20, FileID: 2002, FileName: "second.7z", Version: "2.0", ReviewComplete: true}, {GameScopedID: 10, FileID: 1001, FileName: "first.7z", Version: "1.0", ReviewComplete: true}}})
	result, err := Build(proposalBytes, selectionBytes)
	if err != nil {
		t.Fatal(err)
	}
	policy, err := SealAcquisitionFileSelectionEvidenceTrustPolicy(AcquisitionFileSelectionEvidenceTrustPolicy{SchemaVersion: AcquisitionFileSelectionEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("1", 64), TrustedProducerSHA256: []string{strings.Repeat("2", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("3", 64)}, MaximumTTLSeconds: 500})
	if err != nil {
		t.Fatal(err)
	}
	return proposalBytes, selectionBytes, result, policy
}

func acquisitionSelectionTrustAttestations(t *testing.T, selectionBytes []byte, policy AcquisitionFileSelectionEvidenceTrustPolicy) []AcquisitionFileSelectionEvidenceAttestation {
	t.Helper()
	var selections SelectionSet
	if err := json.Unmarshal(selectionBytes, &selections); err != nil {
		t.Fatal(err)
	}
	subjects := acquisitionFileSelectionTrustSubjects(selections)
	result := make([]AcquisitionFileSelectionEvidenceAttestation, 0, len(subjects))
	for _, subject := range subjects {
		sealed, err := SealAcquisitionFileSelectionEvidenceAttestation(policy, AcquisitionFileSelectionEvidenceAttestation{SubjectType: AcquisitionFileSelectionClaimSubject, GameScopedID: subject.GameScopedID, ClaimSHA256: subject.ClaimSHA256, ProducerSHA256: strings.Repeat("2", 64), ReviewerSHA256: strings.Repeat("3", 64), CompletedUnix: 900, ReviewedUnix: 950, ExpiresUnix: 1100, IndependentReview: true})
		if err != nil {
			t.Fatal(err)
		}
		result = append(result, sealed)
	}
	return result
}
