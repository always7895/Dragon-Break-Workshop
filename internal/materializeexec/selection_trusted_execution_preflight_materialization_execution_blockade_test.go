package materializeexec

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/executionpreflight"
)

func materializationExecutionPreflightBlockadeFixture() executionpreflight.SelectionTrustedExecutionPreflightBlockade {
	hash := strings.Repeat("A", 64)
	result := executionpreflight.SelectionTrustedExecutionPreflightBlockade{
		SchemaVersion: executionpreflight.SelectionTrustedExecutionPreflightBlockadeSchemaVersion,
		DestinationAdmissionBlockadeBindingSHA256: hash,
		MaterializationPlanBlockadeBindingSHA256:  hash,
		LayoutPreflightBlockadeBindingSHA256:      hash,
		LayoutResolutionBlockadeBindingSHA256:     hash,
		StaticLayoutBlockadeBindingSHA256:         hash,
		PayloadAdmissionBlockadeBindingSHA256:     hash,
		StagedContentInventoryBindingSHA256:       hash,
		StagingVerificationBindingSHA256:          hash,
		QuarantineExtractionBindingSHA256:         hash,
		QuarantineVerificationBindingSHA256:       hash,
		DownloadExecutionBlockadeBindingSHA256:    hash,
		SelectionTrustedPlanBindingSHA256:         hash,
		AdaptiveTrustedPlanBindingSHA256:          hash,
		SelectionTrustedManifestBindingSHA256:     hash,
		AdaptiveManifestBindingSHA256:             hash,
		FileSelectionEvidenceTrustBindingSHA256:   hash,
		AcquisitionManifestDocumentSHA256:         hash,
		LinkResolutionTrustBindingSHA256:          hash,
		LinkResolutionDocumentSHA256:              hash,
		DownloadPlanDocumentSHA256:                hash,
		DownloadPlanSHA256:                        hash,
		ManifestEvaluationUnix:                    1_800_000_000,
		LinkResolutionEvaluationUnix:              1_800_000_001,
		DevelopmentOnly:                           true,
		PlanningOnly:                              true,
		ReadOnly:                                  true,
		Blocked:                                   true,
		BlockReason:                               executionpreflight.SelectionTrustedExecutionPreflightBlockadeReason,
	}
	result.BindingSHA256 = executionPreflightBlockadeIdentity(result)
	return result
}

func TestSelectionTrustedExecutionPreflightMaterializationExecutionBlockadeRequiresClosedExecutionPreflightAndDeniesAuthority(t *testing.T) {
	upstream := materializationExecutionPreflightBlockadeFixture()
	inputs := SelectionTrustedExecutionPreflightMaterializationExecutionBlockadeInputs{ExecutionPreflightBlockade: upstream}
	result, err := BuildSelectionTrustedExecutionPreflightMaterializationExecutionBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedExecutionPreflightMaterializationExecutionBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.ExecutionPreflightBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.DestinationAdmissionBlockadeBindingSHA256 != upstream.DestinationAdmissionBlockadeBindingSHA256 ||
		result.MaterializationPlanBlockadeBindingSHA256 != upstream.MaterializationPlanBlockadeBindingSHA256 ||
		result.LayoutPreflightBlockadeBindingSHA256 != upstream.LayoutPreflightBlockadeBindingSHA256 ||
		result.StagingVerificationBindingSHA256 != upstream.StagingVerificationBindingSHA256 ||
		result.DownloadPlanDocumentSHA256 != upstream.DownloadPlanDocumentSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix {
		t.Fatal("upstream selection-trusted execution-preflight lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedExecutionPreflightMaterializationExecutionBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedExecutionPreflightMaterializationExecutionBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedExecutionPreflightMaterializationExecutionAuthorityOpen(result) {
		t.Fatal("materialization-execution blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedExecutionPreflightMaterializationExecutionBlockadeIdentity(result) {
		t.Fatal("materialization-execution blockade binding drifted")
	}
}

func TestSelectionTrustedExecutionPreflightMaterializationExecutionBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := materializationExecutionPreflightBlockadeFixture()
	for name, mutate := range map[string]func(*executionpreflight.SelectionTrustedExecutionPreflightBlockade){
		"missing": func(value *executionpreflight.SelectionTrustedExecutionPreflightBlockade) {
			*value = executionpreflight.SelectionTrustedExecutionPreflightBlockade{}
		},
		"binding": func(value *executionpreflight.SelectionTrustedExecutionPreflightBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *executionpreflight.SelectionTrustedExecutionPreflightBlockade) {
			value.Blocked = false
			value.BindingSHA256 = executionPreflightBlockadeIdentity(*value)
		},
		"authority": func(value *executionpreflight.SelectionTrustedExecutionPreflightBlockade) {
			value.ExecutionPreflightAuthorized = true
			value.BindingSHA256 = executionPreflightBlockadeIdentity(*value)
		},
		"lineage": func(value *executionpreflight.SelectionTrustedExecutionPreflightBlockade) {
			value.DestinationAdmissionBlockadeBindingSHA256 = ""
			value.BindingSHA256 = executionPreflightBlockadeIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedExecutionPreflightMaterializationExecutionBlockade(SelectionTrustedExecutionPreflightMaterializationExecutionBlockadeInputs{ExecutionPreflightBlockade: candidate}); err == nil {
				t.Fatal("drifted execution-preflight blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedExecutionPreflightMaterializationExecutionBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedExecutionPreflightMaterializationExecutionBlockadeInputs{ExecutionPreflightBlockade: materializationExecutionPreflightBlockadeFixture()}
	valid, err := BuildSelectionTrustedExecutionPreflightMaterializationExecutionBlockade(inputs)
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
			candidateValue := reflect.ValueOf(&candidate).Elem()
			candidateValue.FieldByName(name).SetBool(true)
			candidate.BindingSHA256 = selectionTrustedExecutionPreflightMaterializationExecutionBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedExecutionPreflightMaterializationExecutionBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened materialization-execution blockade validated")
			}
		})
	}
}

func TestSelectionTrustedExecutionPreflightMaterializationExecutionBlockadeIsDeterministicAndDoesNotReplaceHistoricalExecute(t *testing.T) {
	inputs := SelectionTrustedExecutionPreflightMaterializationExecutionBlockadeInputs{ExecutionPreflightBlockade: materializationExecutionPreflightBlockadeFixture()}
	first, err := BuildSelectionTrustedExecutionPreflightMaterializationExecutionBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedExecutionPreflightMaterializationExecutionBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("materialization-execution blockade is nondeterministic")
	}
	var historicalExecute func([]byte, []byte, Options) (Receipt, error) = Execute
	if historicalExecute == nil {
		t.Fatal("historical materializeexec Execute API missing")
	}
}
