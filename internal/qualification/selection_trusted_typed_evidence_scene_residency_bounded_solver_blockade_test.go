package qualification

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/progressiveqa"
)

func typedEvidenceTrustFreshnessBlockadeFixture() progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade {
	result := progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade{
		SchemaVersion:                progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeReason,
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

func TestSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := typedEvidenceTrustFreshnessBlockadeFixture()
	inputs := SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeInputs{TypedEvidenceTrustFreshnessBlockade: upstream}
	result, err := BuildSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.TypedEvidenceTrustFreshnessBlockadeSHA256 != upstream.BindingSHA256 ||
		result.ReplacementSetFeatureOntologyBlockadeSHA256 != upstream.ReplacementSetFeatureOntologyBlockadeSHA256 ||
		result.CleanPublicExportQualificationBlockadeSHA256 != upstream.CleanPublicExportQualificationBlockadeSHA256 ||
		result.DependencySBOMLicenseArtifactAttestationSHA256 != upstream.DependencySBOMLicenseArtifactAttestationBlockadeSHA256 ||
		result.CoverageStaticAnalysisBaselineBlockadeSHA256 != upstream.CoverageStaticAnalysisBaselineBlockadeBindingSHA256 ||
		result.BranchEvidenceRetentionPlanBlockadeSHA256 != upstream.BranchEvidenceRetentionPlanBlockadeBindingSHA256 ||
		result.WorkProductEvidenceIndexBlockadeSHA256 != upstream.WorkProductEvidenceIndexBlockadeBindingSHA256 ||
		result.OperationalControlPlaneKernelBlockadeSHA256 != upstream.OperationalControlPlaneKernelBlockadeBindingSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix || result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		sceneResidencyBoundedSolverAuthorityOpen(result) {
		t.Fatal("scene-residency bounded-solver blockade widened authority or drifted")
	}
	if result.BindingSHA256 != sceneResidencyBoundedSolverBlockadeIdentity(result) {
		t.Fatal("scene-residency bounded-solver blockade binding drifted")
	}
}

func TestSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := typedEvidenceTrustFreshnessBlockadeFixture()
	for name, mutate := range map[string]func(*progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade){
		"missing": func(value *progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade) {
			*value = progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade{}
		},
		"binding": func(value *progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade) {
			value.Blocked = false
			value.BindingSHA256 = sceneResidencyBoundedSolverUpstreamIdentity(*value)
		},
		"authority": func(value *progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade) {
			value.ProgressiveQAEvaluationAuthorized = true
			value.BindingSHA256 = sceneResidencyBoundedSolverUpstreamIdentity(*value)
		},
		"lineage": func(value *progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade) {
			value.ReplacementSetFeatureOntologyBlockadeSHA256 = ""
			value.BindingSHA256 = sceneResidencyBoundedSolverUpstreamIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade(
				SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeInputs{TypedEvidenceTrustFreshnessBlockade: candidate},
			); err == nil {
				t.Fatal("drifted typed-evidence-trust-freshness prerequisite admitted")
			}
		})
	}
}

func TestSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeInputs{TypedEvidenceTrustFreshnessBlockade: typedEvidenceTrustFreshnessBlockadeFixture()}
	valid, err := BuildSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade(inputs)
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
			if err := ValidateSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened scene-residency bounded-solver blockade validated")
			}
		})
	}
}

func TestSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockadeInputs{TypedEvidenceTrustFreshnessBlockade: typedEvidenceTrustFreshnessBlockadeFixture()}
	first, err := BuildSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedTypedEvidenceSceneResidencyBoundedSolverBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("scene-residency bounded-solver blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(progressiveqa.SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade{}) {
		t.Fatal("scene-residency bounded-solver operational input surface was introduced")
	}
}
