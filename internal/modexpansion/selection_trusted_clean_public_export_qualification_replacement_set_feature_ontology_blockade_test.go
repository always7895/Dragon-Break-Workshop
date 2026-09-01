package modexpansion

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/publicexport"
)

func cleanPublicExportQualificationBlockadeFixture() publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade {
	result := publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade{
		SchemaVersion:                publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = cleanPublicExportQualificationPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := cleanPublicExportQualificationBlockadeFixture()
	inputs := SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeInputs{CleanPublicExportQualificationBlockade: upstream}
	result, err := BuildSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.CleanPublicExportQualificationBlockadeSHA256 != upstream.BindingSHA256 ||
		result.DependencySBOMLicenseArtifactAttestationBlockadeSHA256 != upstream.DependencySBOMLicenseArtifactAttestationBlockadeSHA256 ||
		result.CoverageStaticAnalysisBaselineBlockadeBindingSHA256 != upstream.CoverageStaticAnalysisBaselineBlockadeBindingSHA256 ||
		result.BranchEvidenceRetentionPlanBlockadeBindingSHA256 != upstream.BranchEvidenceRetentionPlanBlockadeBindingSHA256 ||
		result.WorkProductEvidenceIndexBlockadeBindingSHA256 != upstream.WorkProductEvidenceIndexBlockadeBindingSHA256 ||
		result.OperationalControlPlaneKernelBlockadeBindingSHA256 != upstream.OperationalControlPlaneKernelBlockadeBindingSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		replacementSetFeatureOntologyAuthorityOpen(result) {
		t.Fatal("replacement-set-feature-ontology blockade widened authority or drifted")
	}
	if result.BindingSHA256 != replacementSetFeatureOntologyBlockadeIdentity(result) {
		t.Fatal("replacement-set-feature-ontology blockade binding drifted")
	}
}

func TestSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := cleanPublicExportQualificationBlockadeFixture()
	for name, mutate := range map[string]func(*publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade){
		"missing": func(value *publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade) {
			*value = publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade{}
		},
		"binding": func(value *publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade) {
			value.Blocked = false
			value.BindingSHA256 = cleanPublicExportQualificationPrerequisiteIdentity(*value)
		},
		"authority": func(value *publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade) {
			value.SBOMGenerationAuthorized = true
			value.BindingSHA256 = cleanPublicExportQualificationPrerequisiteIdentity(*value)
		},
		"lineage": func(value *publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade) {
			value.CoverageStaticAnalysisBaselineBlockadeBindingSHA256 = ""
			value.BindingSHA256 = cleanPublicExportQualificationPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade(
				SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeInputs{CleanPublicExportQualificationBlockade: candidate},
			); err == nil {
				t.Fatal("drifted clean-public-export prerequisite admitted")
			}
		})
	}
}

func TestSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeInputs{CleanPublicExportQualificationBlockade: cleanPublicExportQualificationBlockadeFixture()}
	valid, err := BuildSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade(inputs)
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
			candidate.BindingSHA256 = replacementSetFeatureOntologyBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened replacement-set-feature-ontology blockade validated")
			}
		})
	}
}

func TestSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeInputs{CleanPublicExportQualificationBlockade: cleanPublicExportQualificationBlockadeFixture()}
	first, err := BuildSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("replacement-set-feature-ontology blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(publicexport.SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade{}) {
		t.Fatal("replacement-set feature-ontology operational input surface was introduced")
	}
}
