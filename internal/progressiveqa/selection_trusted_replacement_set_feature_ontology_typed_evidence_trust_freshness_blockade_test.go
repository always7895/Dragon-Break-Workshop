package progressiveqa

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/modexpansion"
)

func replacementSetFeatureOntologyBlockadeFixture() modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade {
	result := modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade{
		SchemaVersion:                modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = typedEvidenceTrustFreshnessUpstreamIdentity(result)
	return result
}

func TestSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := replacementSetFeatureOntologyBlockadeFixture()
	inputs := SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeInputs{ReplacementSetFeatureOntologyBlockade: upstream}
	result, err := BuildSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.ReplacementSetFeatureOntologyBlockadeSHA256 != upstream.BindingSHA256 ||
		result.CleanPublicExportQualificationBlockadeSHA256 != upstream.CleanPublicExportQualificationBlockadeSHA256 ||
		result.DependencySBOMLicenseArtifactAttestationBlockadeSHA256 != upstream.DependencySBOMLicenseArtifactAttestationBlockadeSHA256 ||
		result.CoverageStaticAnalysisBaselineBlockadeBindingSHA256 != upstream.CoverageStaticAnalysisBaselineBlockadeBindingSHA256 ||
		result.BranchEvidenceRetentionPlanBlockadeBindingSHA256 != upstream.BranchEvidenceRetentionPlanBlockadeBindingSHA256 ||
		result.WorkProductEvidenceIndexBlockadeBindingSHA256 != upstream.WorkProductEvidenceIndexBlockadeBindingSHA256 ||
		result.OperationalControlPlaneKernelBlockadeBindingSHA256 != upstream.OperationalControlPlaneKernelBlockadeBindingSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		typedEvidenceTrustFreshnessAuthorityOpen(result) {
		t.Fatal("typed-evidence-trust-freshness blockade widened authority or drifted")
	}
	if result.BindingSHA256 != typedEvidenceTrustFreshnessBlockadeIdentity(result) {
		t.Fatal("typed-evidence-trust-freshness blockade binding drifted")
	}
}

func TestSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := replacementSetFeatureOntologyBlockadeFixture()
	for name, mutate := range map[string]func(*modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade){
		"missing": func(value *modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade) {
			*value = modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade{}
		},
		"binding": func(value *modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade) {
			value.Blocked = false
			value.BindingSHA256 = typedEvidenceTrustFreshnessUpstreamIdentity(*value)
		},
		"authority": func(value *modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade) {
			value.SubjectFreshnessEvaluationAuthorized = true
			value.BindingSHA256 = typedEvidenceTrustFreshnessUpstreamIdentity(*value)
		},
		"lineage": func(value *modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade) {
			value.CleanPublicExportQualificationBlockadeSHA256 = ""
			value.BindingSHA256 = typedEvidenceTrustFreshnessUpstreamIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade(
				SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeInputs{ReplacementSetFeatureOntologyBlockade: candidate},
			); err == nil {
				t.Fatal("drifted replacement-set-feature-ontology prerequisite admitted")
			}
		})
	}
}

func TestSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeInputs{ReplacementSetFeatureOntologyBlockade: replacementSetFeatureOntologyBlockadeFixture()}
	valid, err := BuildSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade(inputs)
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
			candidate.BindingSHA256 = typedEvidenceTrustFreshnessBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened typed-evidence-trust-freshness blockade validated")
			}
		})
	}
}

func TestSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockadeInputs{ReplacementSetFeatureOntologyBlockade: replacementSetFeatureOntologyBlockadeFixture()}
	first, err := BuildSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedReplacementSetFeatureOntologyTypedEvidenceTrustFreshnessBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("typed-evidence-trust-freshness blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(modexpansion.SelectionTrustedCleanPublicExportQualificationReplacementSetFeatureOntologyBlockade{}) {
		t.Fatal("typed-evidence-trust-freshness operational input surface was introduced")
	}
}
