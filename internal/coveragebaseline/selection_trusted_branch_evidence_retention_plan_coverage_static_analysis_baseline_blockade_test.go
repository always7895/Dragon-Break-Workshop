package coveragebaseline

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/branchretention"
)

func selectionTrustedBranchEvidenceRetentionPlanBlockadeFixture() branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade {
	result := branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade{
		SchemaVersion:                branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = coverageStaticAnalysisBaselinePrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := selectionTrustedBranchEvidenceRetentionPlanBlockadeFixture()
	inputs := SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeInputs{BranchEvidenceRetentionPlanBlockade: upstream}
	result, err := BuildSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.BranchEvidenceRetentionPlanBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.WorkProductEvidenceIndexBlockadeBindingSHA256 != upstream.WorkProductEvidenceIndexBlockadeBindingSHA256 ||
		result.OperationalControlPlaneKernelBlockadeBindingSHA256 != upstream.OperationalControlPlaneKernelBlockadeBindingSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineAuthorityOpen(result) {
		t.Fatal("coverage-static-analysis-baseline blockade widened authority or drifted")
	}
	if result.BindingSHA256 != selectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeIdentity(result) {
		t.Fatal("coverage-static-analysis-baseline blockade binding drifted")
	}
}

func TestSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := selectionTrustedBranchEvidenceRetentionPlanBlockadeFixture()
	for name, mutate := range map[string]func(*branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade){
		"missing": func(value *branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade) {
			*value = branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade{}
		},
		"binding": func(value *branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade) {
			value.Blocked = false
			value.BindingSHA256 = coverageStaticAnalysisBaselinePrerequisiteIdentity(*value)
		},
		"authority": func(value *branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade) {
			value.BranchRetentionPlanBuildAuthorized = true
			value.BindingSHA256 = coverageStaticAnalysisBaselinePrerequisiteIdentity(*value)
		},
		"lineage": func(value *branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade) {
			value.WorkProductEvidenceIndexBlockadeBindingSHA256 = ""
			value.BindingSHA256 = coverageStaticAnalysisBaselinePrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade(
				SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeInputs{BranchEvidenceRetentionPlanBlockade: candidate},
			); err == nil {
				t.Fatal("drifted evidence-bound coverage-static-analysis-baseline blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeInputs{
		BranchEvidenceRetentionPlanBlockade: selectionTrustedBranchEvidenceRetentionPlanBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened coverage-static-analysis-baseline blockade validated")
			}
		})
	}
}

func TestSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeInputs{
		BranchEvidenceRetentionPlanBlockade: selectionTrustedBranchEvidenceRetentionPlanBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("coverage-static-analysis-baseline blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(branchretention.SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade{}) {
		t.Fatal("coverage-baseline operational input surface was introduced")
	}
	var historicalGenerate func([]byte, []byte) ([]PackageBaseline, Summary, error) = Generate
	var historicalVerify func(Contract, []byte, []byte) (Summary, error) = Verify
	var historicalDecode func([]byte) (Contract, error) = DecodeContract
	if historicalGenerate == nil || historicalVerify == nil || historicalDecode == nil {
		t.Fatal("historical coveragebaseline API missing")
	}
}
