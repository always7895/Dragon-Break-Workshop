package publicexport

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/releaseattestation"
)

func dependencySBOMLicenseArtifactAttestationBlockadeFixture() releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade {
	result := releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade{
		SchemaVersion:                releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = dependencySBOMLicenseArtifactAttestationBlockadeIdentity(result)
	return result
}

func TestSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := dependencySBOMLicenseArtifactAttestationBlockadeFixture()
	inputs := SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeInputs{DependencySBOMLicenseArtifactAttestationBlockade: upstream}
	result, err := BuildSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.DependencySBOMLicenseArtifactAttestationBlockadeSHA256 != upstream.BindingSHA256 ||
		result.CoverageStaticAnalysisBaselineBlockadeBindingSHA256 != upstream.CoverageStaticAnalysisBaselineBlockadeBindingSHA256 ||
		result.BranchEvidenceRetentionPlanBlockadeBindingSHA256 != upstream.BranchEvidenceRetentionPlanBlockadeBindingSHA256 ||
		result.WorkProductEvidenceIndexBlockadeBindingSHA256 != upstream.WorkProductEvidenceIndexBlockadeBindingSHA256 ||
		result.OperationalControlPlaneKernelBlockadeBindingSHA256 != upstream.OperationalControlPlaneKernelBlockadeBindingSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		cleanPublicExportQualificationAuthorityOpen(result) {
		t.Fatal("clean-public-export-qualification blockade widened authority or drifted")
	}
	if result.BindingSHA256 != cleanPublicExportQualificationBlockadeIdentity(result) {
		t.Fatal("clean-public-export-qualification blockade binding drifted")
	}
}

func TestSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := dependencySBOMLicenseArtifactAttestationBlockadeFixture()
	for name, mutate := range map[string]func(*releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade){
		"missing": func(value *releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade) {
			*value = releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade{}
		},
		"binding": func(value *releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade) {
			value.Blocked = false
			value.BindingSHA256 = dependencySBOMLicenseArtifactAttestationBlockadeIdentity(*value)
		},
		"authority": func(value *releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade) {
			value.SBOMGenerationAuthorized = true
			value.BindingSHA256 = dependencySBOMLicenseArtifactAttestationBlockadeIdentity(*value)
		},
		"lineage": func(value *releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade) {
			value.CoverageStaticAnalysisBaselineBlockadeBindingSHA256 = ""
			value.BindingSHA256 = dependencySBOMLicenseArtifactAttestationBlockadeIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade(
				SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeInputs{DependencySBOMLicenseArtifactAttestationBlockade: candidate},
			); err == nil {
				t.Fatal("drifted dependency-attestation prerequisite admitted")
			}
		})
	}
}

func TestSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeInputs{DependencySBOMLicenseArtifactAttestationBlockade: dependencySBOMLicenseArtifactAttestationBlockadeFixture()}
	valid, err := BuildSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade(inputs)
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
			candidate.BindingSHA256 = cleanPublicExportQualificationBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened clean-public-export-qualification blockade validated")
			}
		})
	}
}

func TestSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockadeInputs{DependencySBOMLicenseArtifactAttestationBlockade: dependencySBOMLicenseArtifactAttestationBlockadeFixture()}
	first, err := BuildSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedDependencySBOMLicenseArtifactAttestationCleanPublicExportQualificationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("clean-public-export-qualification blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(releaseattestation.SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade{}) {
		t.Fatal("clean-public-export operational input surface was introduced")
	}
}
