package executionpreflight

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/destinationadmission"
)

func executionPreflightDestinationAdmissionBlockadeFixture() destinationadmission.SelectionTrustedDestinationAdmissionBlockade {
	hash := strings.Repeat("A", 64)
	result := destinationadmission.SelectionTrustedDestinationAdmissionBlockade{
		SchemaVersion:                            destinationadmission.SelectionTrustedDestinationAdmissionBlockadeSchemaVersion,
		MaterializationPlanBlockadeBindingSHA256: hash,
		LayoutPreflightBlockadeBindingSHA256:     hash,
		LayoutResolutionBlockadeBindingSHA256:    hash,
		StaticLayoutBlockadeBindingSHA256:        hash,
		PayloadAdmissionBlockadeBindingSHA256:    hash,
		StagedContentInventoryBindingSHA256:      hash,
		StagingVerificationBindingSHA256:         hash,
		QuarantineExtractionBindingSHA256:        hash,
		QuarantineVerificationBindingSHA256:      hash,
		DownloadExecutionBlockadeBindingSHA256:   hash,
		SelectionTrustedPlanBindingSHA256:        hash,
		AdaptiveTrustedPlanBindingSHA256:         hash,
		SelectionTrustedManifestBindingSHA256:    hash,
		AdaptiveManifestBindingSHA256:            hash,
		FileSelectionEvidenceTrustBindingSHA256:  hash,
		AcquisitionManifestDocumentSHA256:        hash,
		LinkResolutionTrustBindingSHA256:         hash,
		LinkResolutionDocumentSHA256:             hash,
		DownloadPlanDocumentSHA256:               hash,
		DownloadPlanSHA256:                       hash,
		ManifestEvaluationUnix:                   1_800_000_000,
		LinkResolutionEvaluationUnix:             1_800_000_001,
		DevelopmentOnly:                          true,
		PlanningOnly:                             true,
		ReadOnly:                                 true,
		Blocked:                                  true,
		BlockReason:                              destinationadmission.SelectionTrustedDestinationAdmissionBlockadeReason,
	}
	result.BindingSHA256 = destinationAdmissionBlockadeIdentity(result)
	return result
}

func TestSelectionTrustedExecutionPreflightBlockadeRequiresClosedDestinationAdmissionBlockadeAndDeniesAuthority(t *testing.T) {
	upstream := executionPreflightDestinationAdmissionBlockadeFixture()
	inputs := SelectionTrustedExecutionPreflightBlockadeInputs{DestinationAdmissionBlockade: upstream}
	result, err := BuildSelectionTrustedExecutionPreflightBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedExecutionPreflightBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.DestinationAdmissionBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.MaterializationPlanBlockadeBindingSHA256 != upstream.MaterializationPlanBlockadeBindingSHA256 ||
		result.DownloadPlanDocumentSHA256 != upstream.DownloadPlanDocumentSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix {
		t.Fatal("upstream destination-admission lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedExecutionPreflightBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedExecutionPreflightBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedExecutionPreflightAuthorityOpen(result) {
		t.Fatal("execution-preflight blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedExecutionPreflightBlockadeIdentity(result) {
		t.Fatal("execution-preflight blockade binding drifted")
	}
}

func TestSelectionTrustedExecutionPreflightBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := executionPreflightDestinationAdmissionBlockadeFixture()
	for name, mutate := range map[string]func(*destinationadmission.SelectionTrustedDestinationAdmissionBlockade){
		"missing": func(value *destinationadmission.SelectionTrustedDestinationAdmissionBlockade) {
			*value = destinationadmission.SelectionTrustedDestinationAdmissionBlockade{}
		},
		"binding": func(value *destinationadmission.SelectionTrustedDestinationAdmissionBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *destinationadmission.SelectionTrustedDestinationAdmissionBlockade) {
			value.Blocked = false
			value.BindingSHA256 = destinationAdmissionBlockadeIdentity(*value)
		},
		"authority": func(value *destinationadmission.SelectionTrustedDestinationAdmissionBlockade) {
			value.DestinationAdmissionAuthorized = true
			value.BindingSHA256 = destinationAdmissionBlockadeIdentity(*value)
		},
		"lineage": func(value *destinationadmission.SelectionTrustedDestinationAdmissionBlockade) {
			value.MaterializationPlanBlockadeBindingSHA256 = ""
			value.BindingSHA256 = destinationAdmissionBlockadeIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedExecutionPreflightBlockade(SelectionTrustedExecutionPreflightBlockadeInputs{DestinationAdmissionBlockade: candidate}); err == nil {
				t.Fatal("drifted destination-admission blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedExecutionPreflightBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedExecutionPreflightBlockadeInputs{DestinationAdmissionBlockade: executionPreflightDestinationAdmissionBlockadeFixture()}
	valid, err := BuildSelectionTrustedExecutionPreflightBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedExecutionPreflightBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedExecutionPreflightBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened execution-preflight blockade validated")
			}
		})
	}
}

func TestSelectionTrustedExecutionPreflightBlockadeIsDeterministicAndDoesNotReplaceHistoricalInspect(t *testing.T) {
	inputs := SelectionTrustedExecutionPreflightBlockadeInputs{DestinationAdmissionBlockade: executionPreflightDestinationAdmissionBlockadeFixture()}
	first, err := BuildSelectionTrustedExecutionPreflightBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedExecutionPreflightBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("execution-preflight blockade is nondeterministic")
	}
	var historicalInspect func([]byte, []byte, Options) (Result, error) = Inspect
	if historicalInspect == nil {
		t.Fatal("historical execution preflight Inspect API missing")
	}
}
