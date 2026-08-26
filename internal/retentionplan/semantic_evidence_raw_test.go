package retentionplan

import (
	"crypto/sha256"
	"encoding/json"
	"strings"
	"testing"
)

func TestBuildWithTypedSemanticEvidenceRawBindsExactBytesWithoutTrust(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	bundle := semanticEvidenceFixture(input.EvaluationUnix)
	semanticRaw, err := json.Marshal(bundle)
	if err != nil {
		t.Fatalf("marshal semantic evidence: %v", err)
	}

	admission, err := BuildWithTypedSemanticEvidenceRaw(retentionRaw, event134Raw, index, semanticRaw)
	if err != nil {
		t.Fatalf("BuildWithTypedSemanticEvidenceRaw() error = %v", err)
	}
	if !admission.StrictRawJSONAdmission || !admission.ExactRawByteBinding || !admission.SemanticEvidenceTypingComplete {
		t.Fatalf("strict raw semantic evidence admission is incomplete: %+v", admission)
	}
	if admission.SemanticEvidenceTrustComplete || admission.CallerSemanticClaimsAuthoritative || admission.StrictAdmissionSafeToDeleteEnabled || admission.DeletionExecutorIncluded {
		t.Fatal("raw semantic evidence admission overclaimed trust or deletion authority")
	}
	if safetyBoundaryOpened(admission.Safety) || safetyBoundaryOpened(admission.TypedAdmission.Safety) {
		t.Fatal("raw semantic evidence admission widened the safety boundary")
	}
	rawSum := sha256.Sum256(semanticRaw)
	if admission.SemanticEvidenceRawSHA256 != upperHex(rawSum[:]) {
		t.Fatal("raw semantic evidence bytes are not exactly bound")
	}
	if admission.SemanticEvidenceBundleSHA256 != canonicalSemanticEvidenceBundleIdentity(bundle) || admission.SemanticEvidenceBundleSHA256 != admission.TypedAdmission.SemanticEvidenceBundleSHA256 {
		t.Fatal("raw admission lost the canonical semantic evidence identity")
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != semanticEvidenceRawAdmissionIdentity(admission) {
		t.Fatal("raw semantic evidence admission identity is invalid")
	}
	if admission.TypedAdmission.DerivedPlan.Counts.SafeToDelete != 0 || admission.TypedAdmission.DerivedPlan.Decisions[0].Disposition != DispositionKeepUntilFreeze {
		t.Fatal("raw semantic evidence admission enabled SAFE_TO_DELETE before trust")
	}
}

func TestBuildWithTypedSemanticEvidenceRawRejectsUnknownDuplicateCanonicalAndTrailingJSON(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	bundle := semanticEvidenceFixture(input.EvaluationUnix)
	semanticRaw, err := json.Marshal(bundle)
	if err != nil {
		t.Fatalf("marshal semantic evidence: %v", err)
	}

	cases := []struct {
		name string
		raw  []byte
		want string
	}{
		{name: "unknown", raw: []byte(strings.Replace(string(semanticRaw), `"evaluation_unix":`, `"unknown_field":1,"evaluation_unix":`, 1)), want: "unknown field"},
		{name: "duplicate", raw: []byte(strings.Replace(string(semanticRaw), `"evaluation_unix":`, `"evaluation_unix":1,"evaluation_unix":`, 1)), want: "duplicate JSON key"},
		{name: "canonical", raw: []byte(strings.Replace(string(semanticRaw), `"schema_version"`, `"Schema_version"`, 1)), want: "canonical lowercase snake_case"},
		{name: "trailing", raw: append(append([]byte(nil), semanticRaw...), []byte(` {}`)...), want: "trailing JSON"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			_, err := BuildWithTypedSemanticEvidenceRaw(retentionRaw, event134Raw, index, tc.raw)
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("error = %v, want substring %q", err, tc.want)
			}
		})
	}
}

func TestBuildWithTypedSemanticEvidenceRawChangesIdentityOnRawByteDrift(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	bundle := semanticEvidenceFixture(input.EvaluationUnix)
	compact, err := json.Marshal(bundle)
	if err != nil {
		t.Fatalf("marshal compact semantic evidence: %v", err)
	}
	pretty, err := json.MarshalIndent(bundle, "", "  ")
	if err != nil {
		t.Fatalf("marshal pretty semantic evidence: %v", err)
	}

	first, err := BuildWithTypedSemanticEvidenceRaw(retentionRaw, event134Raw, index, compact)
	if err != nil {
		t.Fatalf("compact raw admission error = %v", err)
	}
	second, err := BuildWithTypedSemanticEvidenceRaw(retentionRaw, event134Raw, index, pretty)
	if err != nil {
		t.Fatalf("pretty raw admission error = %v", err)
	}
	if first.SemanticEvidenceBundleSHA256 != second.SemanticEvidenceBundleSHA256 {
		t.Fatal("format-only raw drift changed canonical semantic evidence identity")
	}
	if first.SemanticEvidenceRawSHA256 == second.SemanticEvidenceRawSHA256 || first.AdmissionSHA256 == second.AdmissionSHA256 {
		t.Fatal("format-only raw drift was not captured by exact raw byte binding")
	}
}
