package retentionplan

import (
	"reflect"
	"strings"
	"testing"
)

func TestBuildClassifiesSafeToDeleteWithoutAuthorizingDeletion(t *testing.T) {
	input := InputDocument{
		SchemaVersion:  InputSchemaVersion,
		EvaluationUnix: 1770000000,
		Artifacts: []Artifact{
			fullyQualifiedArchive("archive:old-version"),
		},
	}

	plan, err := Build(input)
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if len(plan.Decisions) != 1 {
		t.Fatalf("decision count = %d, want 1", len(plan.Decisions))
	}
	decision := plan.Decisions[0]
	if decision.Disposition != DispositionSafeToDelete {
		t.Fatalf("disposition = %q, want %q", decision.Disposition, DispositionSafeToDelete)
	}
	if !decision.ImmediatePreDeleteRevalidation {
		t.Fatal("SAFE_TO_DELETE must require immediate pre-delete revalidation")
	}
	if decision.DeletionAuthorized || plan.Safety.DeletionAuthorized || plan.Safety.FilesystemWriteAuthorized || plan.DeletionExecutorIncluded {
		t.Fatal("retention classification opened deletion/write authority")
	}
	if plan.Counts.SafeToDelete != 1 || !plan.CompleteArtifactAccounting || !plan.ImmediatePreDeleteRevalidationRequired {
		t.Fatalf("unexpected plan accounting: %+v", plan)
	}
	if !validUpperSHA256(plan.InputSHA256) || !validUpperSHA256(decision.ArtifactInputSHA256) || !validUpperSHA256(plan.PlanSHA256) || plan.PlanSHA256 != planIdentity(plan) {
		t.Fatal("plan evidence identity is invalid or non-deterministic")
	}
}

func TestBuildRetainsEvidenceRollbackAndInstalledArtifacts(t *testing.T) {
	project := fullyQualifiedArchive("evidence:review")
	project.Kind = KindProjectEvidence
	project.ProjectEvidenceRequired = true
	project.InstalledState = InstalledNotInstalled
	project.InstalledStateVerified = true

	rollback := fullyQualifiedArchive("rollback:prior-set")
	rollback.Kind = KindRollbackMaterial
	rollback.RollbackMaterialRequired = true

	installed := fullyQualifiedArchive("archive:installed")
	installed.InstalledState = InstalledActive

	plan, err := Build(InputDocument{
		SchemaVersion:  InputSchemaVersion,
		EvaluationUnix: 1770000000,
		Artifacts:      []Artifact{installed, rollback, project},
	})
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}

	got := map[string]string{}
	for _, decision := range plan.Decisions {
		got[decision.ArtifactID] = decision.Disposition
		if decision.DeletionAuthorized {
			t.Fatalf("decision %q authorized deletion", decision.ArtifactID)
		}
	}
	want := map[string]string{
		"archive:installed":  DispositionRetainActive,
		"evidence:review":    DispositionRetainProjectEvidence,
		"rollback:prior-set": DispositionRetainRollback,
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("dispositions = %#v, want %#v", got, want)
	}
}

func TestBuildKeepsUncertainArtifactUntilFreeze(t *testing.T) {
	artifact := fullyQualifiedArchive("archive:uncertain")
	artifact.ExactIdentityVerified = false
	artifact.InstalledStateVerified = false
	artifact.InstalledState = InstalledUnknown
	artifact.InstalledStateEvidenceSHA256 = ""
	artifact.ReplacementCoverageComplete = false
	artifact.ReplacementCoverageSHA256 = ""
	artifact.RollbackEvidenceComplete = false
	artifact.RollbackEvidenceSHA256 = ""
	artifact.ModsetFreezeEvidenceComplete = false
	artifact.ModsetFreezeEvidenceSHA256 = ""

	plan, err := Build(InputDocument{
		SchemaVersion:  InputSchemaVersion,
		EvaluationUnix: 1770000000,
		Artifacts:      []Artifact{artifact},
	})
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	decision := plan.Decisions[0]
	if decision.Disposition != DispositionKeepUntilFreeze {
		t.Fatalf("disposition = %q, want %q", decision.Disposition, DispositionKeepUntilFreeze)
	}
	wantBlockers := []string{
		BlockIdentityUnverified,
		BlockInstalledStateUnknown,
		BlockModsetFreezeMissing,
		BlockReplacementIncomplete,
		BlockRollbackEvidenceMissing,
	}
	if !reflect.DeepEqual(decision.Blockers, wantBlockers) {
		t.Fatalf("blockers = %#v, want %#v", decision.Blockers, wantBlockers)
	}
	if decision.ImmediatePreDeleteRevalidation || decision.DeletionAuthorized {
		t.Fatal("uncertain artifact must not be deletion eligible")
	}
}

func TestBuildIsDeterministicAcrossInputOrdering(t *testing.T) {
	first := fullyQualifiedArchive("archive:a")
	second := fullyQualifiedArchive("archive:b")

	planAB, err := Build(InputDocument{SchemaVersion: InputSchemaVersion, EvaluationUnix: 1770000000, Artifacts: []Artifact{first, second}})
	if err != nil {
		t.Fatalf("Build(AB) error = %v", err)
	}
	planBA, err := Build(InputDocument{SchemaVersion: InputSchemaVersion, EvaluationUnix: 1770000000, Artifacts: []Artifact{second, first}})
	if err != nil {
		t.Fatalf("Build(BA) error = %v", err)
	}
	if !reflect.DeepEqual(planAB, planBA) {
		t.Fatalf("plans differ across input ordering\nAB=%+v\nBA=%+v", planAB, planBA)
	}
}

func TestBuildIdentityBindsEvidenceInputs(t *testing.T) {
	first := fullyQualifiedArchive("archive:evidence-bound")
	second := first
	second.RollbackEvidenceSHA256 = strings.Repeat("1", 64)

	planFirst, err := Build(InputDocument{SchemaVersion: InputSchemaVersion, EvaluationUnix: 1770000000, Artifacts: []Artifact{first}})
	if err != nil {
		t.Fatalf("Build(first) error = %v", err)
	}
	planSecond, err := Build(InputDocument{SchemaVersion: InputSchemaVersion, EvaluationUnix: 1770000000, Artifacts: []Artifact{second}})
	if err != nil {
		t.Fatalf("Build(second) error = %v", err)
	}
	if planFirst.InputSHA256 == planSecond.InputSHA256 || planFirst.PlanSHA256 == planSecond.PlanSHA256 || planFirst.Decisions[0].ArtifactInputSHA256 == planSecond.Decisions[0].ArtifactInputSHA256 {
		t.Fatal("evidence identity drift did not change the bound plan identities")
	}
	if planFirst.Decisions[0].Disposition != planSecond.Decisions[0].Disposition {
		t.Fatal("evidence identity binding unexpectedly changed the classification semantics")
	}
}

func TestBuildRejectsDuplicateOrMalformedIdentity(t *testing.T) {
	artifact := fullyQualifiedArchive("archive:dup")
	_, err := Build(InputDocument{
		SchemaVersion:  InputSchemaVersion,
		EvaluationUnix: 1770000000,
		Artifacts:      []Artifact{artifact, artifact},
	})
	if err == nil || !strings.Contains(err.Error(), "duplicate artifact id") {
		t.Fatalf("duplicate error = %v", err)
	}

	artifact.ContentSHA256 = strings.Repeat("a", 64)
	_, err = Build(InputDocument{
		SchemaVersion:  InputSchemaVersion,
		EvaluationUnix: 1770000000,
		Artifacts:      []Artifact{artifact},
	})
	if err == nil || !strings.Contains(err.Error(), "invalid exact identity") {
		t.Fatalf("malformed identity error = %v", err)
	}
}

func fullyQualifiedArchive(id string) Artifact {
	return Artifact{
		ID:                           id,
		Kind:                         KindModArchive,
		SourceIdentitySHA256:         strings.Repeat("A", 64),
		ContentSHA256:                strings.Repeat("B", 64),
		SizeBytes:                    4096,
		InstalledState:               InstalledNotInstalled,
		InstalledStateEvidenceSHA256: strings.Repeat("F", 64),
		ReplacementState:             ReplacementFullyReplaced,
		ReplacementCoverageSHA256:    strings.Repeat("C", 64),
		RollbackEvidenceSHA256:       strings.Repeat("D", 64),
		ModsetFreezeEvidenceSHA256:   strings.Repeat("E", 64),
		ExactIdentityVerified:        true,
		InstalledStateVerified:       true,
		ReplacementCoverageComplete:  true,
		RollbackEvidenceComplete:     true,
		ModsetFreezeEvidenceComplete: true,
	}
}
