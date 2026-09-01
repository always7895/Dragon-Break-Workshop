package e2equalification

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/modarchive"
)

func deterministicArchiveIdentityBlockadeFixture() modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade {
	result := modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade{
		SchemaVersion:                modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockadeReason,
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

func TestSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := deterministicArchiveIdentityBlockadeFixture()
	inputs := SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeInputs{DeterministicArchiveIdentityBlockade: upstream}
	result, err := BuildSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.DeterministicArchiveIdentityBlockadeSHA256 != upstream.BindingSHA256 ||
		result.SceneResidencyBoundedSolverBlockadeSHA256 != upstream.SceneResidencyBoundedSolverBlockadeSHA256 ||
		result.TypedEvidenceTrustFreshnessBlockadeSHA256 != upstream.TypedEvidenceTrustFreshnessBlockadeSHA256 ||
		result.ReplacementSetFeatureOntologyBlockadeSHA256 != upstream.ReplacementSetFeatureOntologyBlockadeSHA256 ||
		result.CleanPublicExportQualificationBlockadeSHA256 != upstream.CleanPublicExportQualificationBlockadeSHA256 ||
		result.DependencySBOMLicenseArtifactAttestationSHA256 != upstream.DependencySBOMLicenseArtifactAttestationSHA256 ||
		result.CoverageStaticAnalysisBaselineBlockadeSHA256 != upstream.CoverageStaticAnalysisBaselineBlockadeSHA256 ||
		result.BranchEvidenceRetentionPlanBlockadeSHA256 != upstream.BranchEvidenceRetentionPlanBlockadeSHA256 ||
		result.WorkProductEvidenceIndexBlockadeSHA256 != upstream.WorkProductEvidenceIndexBlockadeSHA256 ||
		result.OperationalControlPlaneKernelBlockadeSHA256 != upstream.OperationalControlPlaneKernelBlockadeSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix || result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		sceneResidencyBoundedSolverAuthorityOpen(result) {
		t.Fatal("deterministic archive identity blockade widened authority or drifted")
	}
	if result.BindingSHA256 != sceneResidencyBoundedSolverBlockadeIdentity(result) {
		t.Fatal("deterministic archive identity blockade binding drifted")
	}
}

func TestSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := deterministicArchiveIdentityBlockadeFixture()
	for name, mutate := range map[string]func(*modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade){
		"missing": func(value *modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade) {
			*value = modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade{}
		},
		"binding": func(value *modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade) {
			value.Blocked = false
			value.BindingSHA256 = sceneResidencyBoundedSolverUpstreamIdentity(*value)
		},
		"authority": func(value *modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade) {
			value.ProgressiveQAEvaluationAuthorized = true
			value.BindingSHA256 = sceneResidencyBoundedSolverUpstreamIdentity(*value)
		},
		"lineage": func(value *modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade) {
			value.ReplacementSetFeatureOntologyBlockadeSHA256 = ""
			value.BindingSHA256 = sceneResidencyBoundedSolverUpstreamIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade(
				SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeInputs{DeterministicArchiveIdentityBlockade: candidate},
			); err == nil {
				t.Fatal("drifted scene-residency bounded-solver prerequisite admitted")
			}
		})
	}
}

func TestSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeInputs{DeterministicArchiveIdentityBlockade: deterministicArchiveIdentityBlockadeFixture()}
	valid, err := BuildSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade(inputs)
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
			if err := ValidateSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened scene-residency bounded-solver blockade validated")
			}
		})
	}
}

func TestSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeInputs{DeterministicArchiveIdentityBlockade: deterministicArchiveIdentityBlockadeFixture()}
	first, err := BuildSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("deterministic archive identity blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(modarchive.SelectionTrustedSceneResidencyBoundedSolverDeterministicArchiveIdentityBlockade{}) {
		t.Fatal("deterministic archive identity operational input surface was introduced")
	}
}
