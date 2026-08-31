package retentionplan

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/workproductindex"
)

func selectionTrustedWorkProductEvidenceIndexBlockadeFixture() workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade {
	result := workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade{
		SchemaVersion:                workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = retentionPlanWorkProductEvidenceIndexPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := selectionTrustedWorkProductEvidenceIndexBlockadeFixture()
	inputs := SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeInputs{WorkProductEvidenceIndexBlockade: upstream}
	result, err := BuildSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.WorkProductEvidenceIndexBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.OperationalControlPlaneKernelBlockadeBindingSHA256 != upstream.OperationalControlPlaneKernelBlockadeBindingSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedWorkProductEvidenceIndexRetentionPlanAuthorityOpen(result) {
		t.Fatal("retention-plan blockade widened authority or drifted")
	}
	if result.BindingSHA256 != selectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeIdentity(result) {
		t.Fatal("retention-plan blockade binding drifted")
	}
}

func TestSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := selectionTrustedWorkProductEvidenceIndexBlockadeFixture()
	for name, mutate := range map[string]func(*workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade){
		"missing": func(value *workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade) {
			*value = workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade{}
		},
		"binding": func(value *workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade) {
			value.Blocked = false
			value.BindingSHA256 = retentionPlanWorkProductEvidenceIndexPrerequisiteIdentity(*value)
		},
		"authority": func(value *workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade) {
			value.WorkProductEvidenceIndexBuildAuthorized = true
			value.BindingSHA256 = retentionPlanWorkProductEvidenceIndexPrerequisiteIdentity(*value)
		},
		"lineage": func(value *workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade) {
			value.OperationalControlPlaneKernelBlockadeBindingSHA256 = ""
			value.BindingSHA256 = retentionPlanWorkProductEvidenceIndexPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade(
				SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeInputs{WorkProductEvidenceIndexBlockade: candidate},
			); err == nil {
				t.Fatal("drifted work-product-evidence-index blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeInputs{
		WorkProductEvidenceIndexBlockade: selectionTrustedWorkProductEvidenceIndexBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened retention-plan blockade validated")
			}
		})
	}
}

func TestSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeInputs{
		WorkProductEvidenceIndexBlockade: selectionTrustedWorkProductEvidenceIndexBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("retention-plan blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade{}) {
		t.Fatal("retention operational input surface was introduced")
	}
	var historicalAdmission func([]byte, []byte, workproductindex.IndexDocument) (Admission, error) = BuildBoundToEvent134Raw
	var historicalBuild func(InputDocument) (Plan, error) = Build
	if historicalAdmission == nil || historicalBuild == nil {
		t.Fatal("historical retentionplan API missing")
	}
}
