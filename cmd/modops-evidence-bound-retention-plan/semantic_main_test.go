package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/retentionplan"
)

func TestRunAdmitsStrictRawSemanticEvidenceWithoutTrust(t *testing.T) {
	paths := writeCLIFixture(t, false)
	semanticPath := filepath.Join(filepath.Dir(paths.retentionInput), "semantic-evidence.json")
	bundle := retentionplan.SemanticEvidenceBundle{
		SchemaVersion:  retentionplan.SemanticEvidenceBundleSchemaVersion,
		EvaluationUnix: 1770000000,
		Records: []retentionplan.SemanticEvidenceRecord{
			{ID: "semantic-installed", ArtifactID: "archive:old", WorkProductID: "archive-old", SubjectContentSHA256: strings.Repeat("B", 64), Kind: retentionplan.SemanticKindInstalledState, Outcome: retentionplan.InstalledNotInstalled, EvidenceSHA256: strings.Repeat("C", 64), ObservedAtUnix: 1769999940, ExpiresAtUnix: 1770003600},
			{ID: "semantic-replacement", ArtifactID: "archive:old", WorkProductID: "archive-old", SubjectContentSHA256: strings.Repeat("B", 64), Kind: retentionplan.SemanticKindReplacementCoverage, Outcome: retentionplan.ReplacementFullyReplaced, EvidenceSHA256: strings.Repeat("D", 64), ObservedAtUnix: 1769999940, ExpiresAtUnix: 1770003600},
			{ID: "semantic-rollback", ArtifactID: "archive:old", WorkProductID: "archive-old", SubjectContentSHA256: strings.Repeat("B", 64), Kind: retentionplan.SemanticKindRollback, Outcome: retentionplan.SemanticOutcomeComplete, EvidenceSHA256: strings.Repeat("E", 64), ObservedAtUnix: 1769999940, ExpiresAtUnix: 1770003600},
			{ID: "semantic-freeze", ArtifactID: "archive:old", WorkProductID: "archive-old", SubjectContentSHA256: strings.Repeat("B", 64), Kind: retentionplan.SemanticKindModsetFreeze, Outcome: retentionplan.SemanticOutcomeComplete, EvidenceSHA256: strings.Repeat("F", 64), ObservedAtUnix: 1769999940, ExpiresAtUnix: 1770003600},
		},
	}
	semanticRaw, err := json.Marshal(bundle)
	if err != nil {
		t.Fatalf("marshal semantic fixture: %v", err)
	}
	if err := os.WriteFile(semanticPath, semanticRaw, 0o600); err != nil {
		t.Fatalf("write semantic fixture: %v", err)
	}

	var out bytes.Buffer
	if err := run([]string{
		"--event134-input", paths.event134Input,
		"--event134-index", paths.event134Index,
		"--retention-input", paths.retentionInput,
		"--semantic-evidence", semanticPath,
	}, &out); err != nil {
		t.Fatalf("run() error = %v", err)
	}
	var admission retentionplan.SemanticEvidenceRawAdmission
	if err := json.Unmarshal(out.Bytes(), &admission); err != nil {
		t.Fatalf("decode semantic CLI output: %v", err)
	}
	if !admission.StrictRawJSONAdmission || !admission.ExactRawByteBinding || !admission.SemanticEvidenceTypingComplete {
		t.Fatalf("raw semantic CLI admission incomplete: %+v", admission)
	}
	if admission.SemanticEvidenceTrustComplete || admission.StrictAdmissionSafeToDeleteEnabled || admission.DeletionExecutorIncluded {
		t.Fatal("raw semantic CLI admission overclaimed trust or deletion authority")
	}
	if admission.TypedAdmission.DerivedPlan.Counts.SafeToDelete != 0 || admission.TypedAdmission.DerivedPlan.Decisions[0].Disposition != retentionplan.DispositionKeepUntilFreeze {
		t.Fatal("raw semantic CLI admission enabled SAFE_TO_DELETE before trust")
	}
}

func TestRunRejectsNonCanonicalSemanticEvidenceJSON(t *testing.T) {
	paths := writeCLIFixture(t, false)
	semanticPath := filepath.Join(filepath.Dir(paths.retentionInput), "semantic-evidence.json")
	raw := []byte(`{"Schema_version":"modops.event143-retention-semantic-evidence-bundle.v1","evaluation_unix":1770000000,"records":[]}`)
	raw = bytes.ReplaceAll(raw, []byte(`\"`), []byte(`"`))
	if err := os.WriteFile(semanticPath, raw, 0o600); err != nil {
		t.Fatalf("write semantic fixture: %v", err)
	}

	var out bytes.Buffer
	err := run([]string{
		"--event134-input", paths.event134Input,
		"--event134-index", paths.event134Index,
		"--retention-input", paths.retentionInput,
		"--semantic-evidence", semanticPath,
	}, &out)
	if err == nil || !strings.Contains(err.Error(), "canonical lowercase snake_case") {
		t.Fatalf("non-canonical semantic JSON error = %v", err)
	}
}
