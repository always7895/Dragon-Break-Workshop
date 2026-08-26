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

	admission, err := BuildBoundToEvent134(input, raw, index)
	if err != nil {
		t.Fatalf("BuildBoundToEvent134() error = %v", err)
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
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != admissionIdentity(admission) {
		t.Fatal("admission identity is invalid or non-deterministic")
	}
}

func TestBuildBoundToEvent134RejectsUnboundArtifactIdentity(t *testing.T) {
	raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	input.Artifacts[0].ContentSHA256 = strings.Repeat("1", 64)

	_, err := BuildBoundToEvent134(input, raw, index)
	if err == nil || !strings.Contains(err.Error(), "exact source/content/size identity does not match Event134") {
		t.Fatalf("identity mismatch error = %v", err)
	}
}

func TestBuildBoundToEvent134RejectsUnboundEvidence(t *testing.T) {
	raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	input.Artifacts[0].RollbackEvidenceSHA256 = strings.Repeat("1", 64)

	_, err := BuildBoundToEvent134(input, raw, index)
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

	_, err := BuildBoundToEvent134(input, raw, index)
	if err == nil || !strings.Contains(err.Error(), "is reused by multiple retention artifacts") {
		t.Fatalf("reused work-product error = %v", err)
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
			{
				ID:                   "evidence-freeze",
				SubjectWorkProductID: "archive-old",
				SubjectContentSHA256: lower("b"),
				Tier:                 workproductindex.EvidenceTierHot,
				ContentSHA256:        lower("f"),
				SizeBytes:            101,
				RetentionClass:       workproductindex.RetentionActive,
			},
			{
				ID:                   "evidence-install",
				SubjectWorkProductID: "archive-old",
				SubjectContentSHA256: lower("b"),
				Tier:                 workproductindex.EvidenceTierHot,
				ContentSHA256:        lower("c"),
				SizeBytes:            102,
				RetentionClass:       workproductindex.RetentionActive,
			},
			{
				ID:                   "evidence-replace",
				SubjectWorkProductID: "archive-old",
				SubjectContentSHA256: lower("b"),
				Tier:                 workproductindex.EvidenceTierHot,
				ContentSHA256:        lower("d"),
				SizeBytes:            103,
				RetentionClass:       workproductindex.RetentionActive,
			},
			{
				ID:                   "evidence-rollback",
				SubjectWorkProductID: "archive-old",
				SubjectContentSHA256: lower("b"),
				Tier:                 workproductindex.EvidenceTierHot,
				ContentSHA256:        lower("e"),
				SizeBytes:            104,
				RetentionClass:       workproductindex.RetentionActive,
			},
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
