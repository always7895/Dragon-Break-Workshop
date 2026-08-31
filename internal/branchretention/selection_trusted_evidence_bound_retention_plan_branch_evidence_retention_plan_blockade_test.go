package branchretention

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/retentionplan"
)

func selectionTrustedEvidenceBoundRetentionPlanBlockadeFixture() retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade {
	result := retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade{
		SchemaVersion:                retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = branchEvidenceRetentionPlanPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := selectionTrustedEvidenceBoundRetentionPlanBlockadeFixture()
	inputs := SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeInputs{EvidenceBoundRetentionPlanBlockade: upstream}
	result, err := BuildSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.EvidenceBoundRetentionPlanBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.WorkProductEvidenceIndexBlockadeBindingSHA256 != upstream.WorkProductEvidenceIndexBlockadeBindingSHA256 ||
		result.OperationalControlPlaneKernelBlockadeBindingSHA256 != upstream.OperationalControlPlaneKernelBlockadeBindingSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanAuthorityOpen(result) {
		t.Fatal("branch-evidence-retention-plan blockade widened authority or drifted")
	}
	if result.BindingSHA256 != selectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeIdentity(result) {
		t.Fatal("branch-evidence-retention-plan blockade binding drifted")
	}
}

func TestSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := selectionTrustedEvidenceBoundRetentionPlanBlockadeFixture()
	for name, mutate := range map[string]func(*retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade){
		"missing": func(value *retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade) {
			*value = retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade{}
		},
		"binding": func(value *retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade) {
			value.Blocked = false
			value.BindingSHA256 = branchEvidenceRetentionPlanPrerequisiteIdentity(*value)
		},
		"authority": func(value *retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade) {
			value.RetentionPlanBuildAuthorized = true
			value.BindingSHA256 = branchEvidenceRetentionPlanPrerequisiteIdentity(*value)
		},
		"lineage": func(value *retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade) {
			value.WorkProductEvidenceIndexBlockadeBindingSHA256 = ""
			value.BindingSHA256 = branchEvidenceRetentionPlanPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade(
				SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeInputs{EvidenceBoundRetentionPlanBlockade: candidate},
			); err == nil {
				t.Fatal("drifted evidence-bound branch-evidence-retention-plan blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeInputs{
		EvidenceBoundRetentionPlanBlockade: selectionTrustedEvidenceBoundRetentionPlanBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened branch-evidence-retention-plan blockade validated")
			}
		})
	}
}

func TestSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeInputs{
		EvidenceBoundRetentionPlanBlockade: selectionTrustedEvidenceBoundRetentionPlanBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("branch-evidence-retention-plan blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade{}) {
		t.Fatal("branch-retention operational input surface was introduced")
	}
	var historicalBuild func(Spec) (Plan, error) = BuildPlan
	var historicalDecode func([]byte) (Plan, error) = DecodePlan
	var historicalEncode func(Plan) ([]byte, error) = EncodePlan
	if historicalBuild == nil || historicalDecode == nil || historicalEncode == nil {
		t.Fatal("historical branchretention API missing")
	}
}
