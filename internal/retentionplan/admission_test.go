package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/workproductindex"
)

func TestBuildBoundToEvent134DerivesIdentityAndFailsClosedWithoutTypedSemantics(t *testing.T) {
	raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	input.Artifacts[0].ExactIdentityVerified = false
	retentionRaw := marshalRetentionFixture(t, input)

	admission, err := BuildBoundToEvent134Raw(retentionRaw, raw, index)
	if err != nil {
		t.Fatalf("BuildBoundToEvent134Raw() error = %v", err)
	}
	if !admission.ExactUpstreamArchiveEvidenceBinding || !admission.UpstreamEvidenceSubjectBindingVerified || !admission.StrictRawJSONCLIAdmission {
		t.Fatalf("strict upstream admission properties missing: %+v", admission)
	}
	if admission.CallerExactIdentityClaimAuthoritative {
		t.Fatal("caller exact-identity boolean must not be authoritative")
	}
	if admission.SemanticEvidenceTypingComplete || admission.StrictAdmissionSafeToDeleteEnabled {
		t.Fatal("untyped Event134 evidence must not enable strict SAFE_TO_DELETE")
	}
	if admission.Plan.Counts.SafeToDelete != 0 || admission.Plan.Counts.KeepUntilModsetFreeze != 1 {
		t.Fatalf("unexpected admitted counts: %+v", admission.Plan.Counts)
	}
	decision := admission.Plan.Decisions[0]
	if decision.Disposition != DispositionKeepUntilFreeze {
		t.Fatalf("admitted disposition = %q, want %q", decision.Disposition, DispositionKeepUntilFreeze)
	}
	if len(decision.Blockers) != 1 || decision.Blockers[0] != BlockSemanticEvidenceTyping {
		t.Fatalf("admitted blockers = %#v", decision.Blockers)
	}
	if decision.ImmediatePreDeleteRevalidation || decision.DeletionAuthorized || admission.Safety.DeletionAuthorized || admission.Safety.FilesystemWriteAuthorized {
		t.Fatal("strict admission opened deletion or write authority")
	}
	if !validUpperSHA256(admission.RetentionInputDocumentSHA256) || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != admissionIdentity(admission) {
		t.Fatal("admission byte/evidence identity is invalid or non-deterministic")
	}
}

func TestBuildBoundToEvent134RejectsUnboundArtifactIdentity(t *testing.T) {
	raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	input.Artifacts[0].ContentSHA256 = strings.Repeat("1", 64)

	_, err := BuildBoundToEvent134Raw(marshalRetentionFixture(t, input), raw, index)
	if err == nil || !strings.Contains(err.Error(), "exact source/content/size identity does not match Event134") {
		t.Fatalf("identity mismatch error = %v", err)
	}
}

func TestBuildBoundToEvent134RejectsUnboundEvidence(t *testing.T) {
	raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	input.Artifacts[0].RollbackEvidenceSHA256 = strings.Repeat("1", 64)

	_, err := BuildBoundToEvent134Raw(marshalRetentionFixture(t, input), raw, index)
	if err == nil || !strings.Contains(err.Error(), "rollback evidence is not bound") {
		t.Fatalf("unbound evidence error = %v", err)
	}
}

func TestBuildBoundToEvent134RejectsReusedWorkProduct(t *testing.T) {
	raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	second := input.Artifacts[0]
	second.ID = "archive:second"
	input.Artifacts = append(input.Artifacts, second)

	_, err := BuildBoundToEvent134Raw(marshalRetentionFixture(t, input), raw, index)
	if err == nil || !strings.Contains(err.Error(), "is reused by multiple retention artifacts") {
		t.Fatalf("reused work-product error = %v", err)
	}
}

func TestBuildBoundToEvent134RawBindsExactRetentionBytes(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	compact := marshalRetentionFixture(t, input)
	indented, err := json.MarshalIndent(input, "", "  ")
	if err != nil {
		t.Fatalf("marshal indented retention fixture: %v", err)
	}
	first, err := BuildBoundToEvent134Raw(compact, event134Raw, index)
	if err != nil {
		t.Fatalf("compact admission error = %v", err)
	}
	second, err := BuildBoundToEvent134Raw(indented, event134Raw, index)
	if err != nil {
		t.Fatalf("indented admission error = %v", err)
	}
	if first.RetentionInputDocumentSHA256 == second.RetentionInputDocumentSHA256 || first.AdmissionSHA256 == second.AdmissionSHA256 {
		t.Fatal("exact raw retention-byte drift did not change strict admission identity")
	}
	if first.Plan.PlanSHA256 != second.Plan.PlanSHA256 {
		t.Fatal("format-only raw drift changed normalized retention-plan semantics")
	}
}

func event134Fixture(t *testing.T) ([]byte, workproductindex.IndexDocument) {
	t.Helper()
	lower := func(value string) string { return strings.Repeat(value, 64) }
	input := workproductindex.InputDocument{
		SchemaVersion: workproductindex.InputSchemaVersion,
		WorkProducts: []workproductindex.WorkProduct{
			{
				ID:                   "archive-old",
				Kind:                 "archive",
				SourceIdentitySHA256: lower("a"),
				ContentSHA256:        lower("b"),
				SizeBytes:            4096,
				Status:               workproductindex.StatusVerifiedPresent,
				EvidenceRefs: []string{
					"evidence-freeze",
					"evidence-install",
					"evidence-replace",
					"evidence-rollback",
				},
				DirtyScopes: []string{"archive"},
			},
		},
		Evidence: []workproductindex.EvidenceRecord{
			{ID: "evidence-freeze", SubjectWorkProductID: "archive-old", SubjectContentSHA256: lower("b"), Tier: workproductindex.EvidenceTierHot, ContentSHA256: lower("f"), SizeBytes: 101, RetentionClass: workproductindex.RetentionActive},
			{ID: "evidence-install", SubjectWorkProductID: "archive-old", SubjectContentSHA256: lower("b"), Tier: workproductindex.EvidenceTierHot, ContentSHA256: lower("c"), SizeBytes: 102, RetentionClass: workproductindex.RetentionActive},
			{ID: "evidence-replace", SubjectWorkProductID: "archive-old", SubjectContentSHA256: lower("b"), Tier: workproductindex.EvidenceTierHot, ContentSHA256: lower("d"), SizeBytes: 103, RetentionClass: workproductindex.RetentionActive},
			{ID: "evidence-rollback", SubjectWorkProductID: "archive-old", SubjectContentSHA256: lower("b"), Tier: workproductindex.EvidenceTierHot, ContentSHA256: lower("e"), SizeBytes: 104, RetentionClass: workproductindex.RetentionActive},
		},
	}
	raw, err := json.Marshal(input)
	if err != nil {
		t.Fatalf("marshal Event134 fixture: %v", err)
	}
	index, err := workproductindex.BuildBytes(raw)
	if err != nil {
		t.Fatalf("BuildBytes(Event134 fixture) error = %v", err)
	}
	return raw, index
}

func marshalRetentionFixture(t *testing.T, input InputDocument) []byte {
	t.Helper()
	raw, err := json.Marshal(input)
	if err != nil {
		t.Fatalf("marshal retention fixture: %v", err)
	}
	return raw
}

func strictRetentionFixture() InputDocument {
	return InputDocument{
		SchemaVersion:  InputSchemaVersion,
		EvaluationUnix: 1770000000,
		Artifacts: []Artifact{
			{
				ID:                           "archive:old",
				Kind:                         KindModArchive,
				WorkProductID:                "archive-old",
				SourceIdentitySHA256:         strings.Repeat("A", 64),
				ContentSHA256:                strings.Repeat("B", 64),
				SizeBytes:                    4096,
				InstalledState:               InstalledNotInstalled,
				InstalledStateEvidenceSHA256: strings.Repeat("C", 64),
				ReplacementState:             ReplacementFullyReplaced,
				ReplacementCoverageSHA256:    strings.Repeat("D", 64),
				RollbackEvidenceSHA256:       strings.Repeat("E", 64),
				ModsetFreezeEvidenceSHA256:   strings.Repeat("F", 64),
				ExactIdentityVerified:        true,
				InstalledStateVerified:       true,
				ReplacementCoverageComplete:  true,
				RollbackEvidenceComplete:     true,
				ModsetFreezeEvidenceComplete: true,
			},
		},
	}
}
