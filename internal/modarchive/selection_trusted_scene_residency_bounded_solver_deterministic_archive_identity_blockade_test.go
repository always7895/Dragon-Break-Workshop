package modarchive

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/qualification"
)

func sceneResidencyBoundedSolverBlockadeFixture() qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade {
	result := qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade{
		SchemaVersion:                qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = sceneResidencyBoundedSolverUpstreamIdentity(result)
	return result
}

func TestSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := sceneResidencyBoundedSolverBlockadeFixture()
	inputs := SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeInputs{SceneResidencyBoundedSolverBlockade: upstream}
	result, err := BuildSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.SceneResidencyBoundedSolverBlockadeSHA256 != upstream.BindingSHA256 ||
		result.TypedEvidenceTrustFreshnessBlockadeSHA256 != upstream.TypedEvidenceTrustFreshnessBlockadeSHA256 ||
		result.ReplacementSetFeatureOntologyBlockadeSHA256 != upstream.ReplacementSetFeatureOntologyBlockadeSHA256 ||
		result.CleanPublicExportQualificationBlockadeSHA256 != upstream.CleanPublicExportQualificationBlockadeSHA256 ||
		result.DependencySBOMLicenseArtifactAttestationSHA256 != upstream.DependencySBOMLicenseArtifactAttestationSHA256 ||
		result.CoverageStaticAnalysisBaselineBlockadeSHA256 != upstream.CoverageStaticAnalysisBaselineBlockadeSHA256 ||
		result.BranchEvidenceRetentionPlanBlockadeSHA256 != upstream.BranchEvidenceRetentionPlanBlockadeSHA256 ||
		result.WorkProductEvidenceIndexBlockadeSHA256 != upstream.WorkProductEvidenceIndexBlockadeSHA256 ||
		result.OperationalControlPlaneKernelBlockadeSHA256 != upstream.OperationalControlPlaneKernelBlockadeSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix || result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		sceneResidencyBoundedSolverAuthorityOpen(result) {
		t.Fatal("deterministic archive identity blockade widened authority or drifted")
	}
	if result.BindingSHA256 != sceneResidencyBoundedSolverBlockadeIdentity(result) {
		t.Fatal("deterministic archive identity blockade binding drifted")
	}
}

func TestSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := sceneResidencyBoundedSolverBlockadeFixture()
	for name, mutate := range map[string]func(*qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade){
		"missing": func(value *qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade) {
			*value = qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade{}
		},
		"binding": func(value *qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade) {
			value.Blocked = false
			value.BindingSHA256 = sceneResidencyBoundedSolverUpstreamIdentity(*value)
		},
		"authority": func(value *qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade) {
			value.ProgressiveQAEvaluationAuthorized = true
			value.BindingSHA256 = sceneResidencyBoundedSolverUpstreamIdentity(*value)
		},
		"lineage": func(value *qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade) {
			value.ReplacementSetFeatureOntologyBlockadeSHA256 = ""
			value.BindingSHA256 = sceneResidencyBoundedSolverUpstreamIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade(
				SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeInputs{SceneResidencyBoundedSolverBlockade: candidate},
			); err == nil {
				t.Fatal("drifted scene-residency bounded-solver prerequisite admitted")
			}
		})
	}
}

func TestSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeInputs{SceneResidencyBoundedSolverBlockade: sceneResidencyBoundedSolverBlockadeFixture()}
	valid, err := BuildSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	value := reflect.ValueOf(&valid).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		if field.Kind() != reflect.Bool || name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked" {
			continue
		}
		t.Run(name, func(t *testing.T) {
			candidate := valid
			reflect.ValueOf(&candidate).Elem().FieldByName(name).SetBool(true)
			candidate.BindingSHA256 = sceneResidencyBoundedSolverBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened scene-residency bounded-solver blockade validated")
			}
		})
	}
}

func TestSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeInputs{SceneResidencyBoundedSolverBlockade: sceneResidencyBoundedSolverBlockadeFixture()}
	first, err := BuildSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("deterministic archive identity blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(qualification.SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade{}) {
		t.Fatal("deterministic archive identity operational input surface was introduced")
	}
}
