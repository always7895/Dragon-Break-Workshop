package destinationadmission

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/materializationplan"
)

func destinationAdmissionMaterializationPlanBlockadeFixture() materializationplan.SelectionTrustedMaterializationPlanBlockade {
	hash := strings.Repeat("A", 64)
	result := materializationplan.SelectionTrustedMaterializationPlanBlockade{
		SchemaVersion:                           materializationplan.SelectionTrustedMaterializationPlanBlockadeSchemaVersion,
		LayoutPreflightBlockadeBindingSHA256:    hash,
		LayoutResolutionBlockadeBindingSHA256:   hash,
		StaticLayoutBlockadeBindingSHA256:       hash,
		PayloadAdmissionBlockadeBindingSHA256:   hash,
		StagedContentInventoryBindingSHA256:     hash,
		StagingVerificationBindingSHA256:        hash,
		QuarantineExtractionBindingSHA256:       hash,
		QuarantineVerificationBindingSHA256:     hash,
		DownloadExecutionBlockadeBindingSHA256:  hash,
		SelectionTrustedPlanBindingSHA256:       hash,
		AdaptiveTrustedPlanBindingSHA256:        hash,
		SelectionTrustedManifestBindingSHA256:   hash,
		AdaptiveManifestBindingSHA256:           hash,
		FileSelectionEvidenceTrustBindingSHA256: hash,
		AcquisitionManifestDocumentSHA256:       hash,
		LinkResolutionTrustBindingSHA256:        hash,
		LinkResolutionDocumentSHA256:            hash,
		DownloadPlanDocumentSHA256:              hash,
		DownloadPlanSHA256:                      hash,
		ManifestEvaluationUnix:                  1_800_000_000,
		LinkResolutionEvaluationUnix:            1_800_000_001,
		DevelopmentOnly:                         true,
		PlanningOnly:                            true,
		ReadOnly:                                true,
		Blocked:                                 true,
		BlockReason:                             materializationplan.SelectionTrustedMaterializationPlanBlockadeReason,
	}
	result.BindingSHA256 = materializationPlanBlockadeIdentity(result)
	return result
}

func TestSelectionTrustedDestinationAdmissionBlockadeRequiresClosedMaterializationPlanBlockadeAndDeniesAuthority(t *testing.T) {
	upstream := destinationAdmissionMaterializationPlanBlockadeFixture()
	inputs := SelectionTrustedDestinationAdmissionBlockadeInputs{MaterializationPlanBlockade: upstream}
	result, err := BuildSelectionTrustedDestinationAdmissionBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedDestinationAdmissionBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.MaterializationPlanBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.LayoutPreflightBlockadeBindingSHA256 != upstream.LayoutPreflightBlockadeBindingSHA256 ||
		result.DownloadPlanDocumentSHA256 != upstream.DownloadPlanDocumentSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix {
		t.Fatal("upstream selection-trusted materialization-plan lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedDestinationAdmissionBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedDestinationAdmissionBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedDestinationAdmissionAuthorityOpen(result) {
		t.Fatal("destination-admission blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedDestinationAdmissionBlockadeIdentity(result) {
		t.Fatal("destination-admission blockade binding drifted")
	}
}

func TestSelectionTrustedDestinationAdmissionBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := destinationAdmissionMaterializationPlanBlockadeFixture()
	for name, mutate := range map[string]func(*materializationplan.SelectionTrustedMaterializationPlanBlockade){
		"missing": func(value *materializationplan.SelectionTrustedMaterializationPlanBlockade) {
			*value = materializationplan.SelectionTrustedMaterializationPlanBlockade{}
		},
		"binding": func(value *materializationplan.SelectionTrustedMaterializationPlanBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *materializationplan.SelectionTrustedMaterializationPlanBlockade) {
			value.Blocked = false
			value.BindingSHA256 = materializationPlanBlockadeIdentity(*value)
		},
		"authority": func(value *materializationplan.SelectionTrustedMaterializationPlanBlockade) {
			value.MaterializationPlanAuthorized = true
			value.BindingSHA256 = materializationPlanBlockadeIdentity(*value)
		},
		"lineage": func(value *materializationplan.SelectionTrustedMaterializationPlanBlockade) {
			value.LayoutPreflightBlockadeBindingSHA256 = ""
			value.BindingSHA256 = materializationPlanBlockadeIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedDestinationAdmissionBlockade(SelectionTrustedDestinationAdmissionBlockadeInputs{MaterializationPlanBlockade: candidate}); err == nil {
				t.Fatal("drifted materialization-plan blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedDestinationAdmissionBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedDestinationAdmissionBlockadeInputs{MaterializationPlanBlockade: destinationAdmissionMaterializationPlanBlockadeFixture()}
	valid, err := BuildSelectionTrustedDestinationAdmissionBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedDestinationAdmissionBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedDestinationAdmissionBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened destination-admission blockade validated")
			}
		})
	}
}

func TestSelectionTrustedDestinationAdmissionBlockadeIsDeterministicAndDoesNotReplaceHistoricalInspect(t *testing.T) {
	inputs := SelectionTrustedDestinationAdmissionBlockadeInputs{MaterializationPlanBlockade: destinationAdmissionMaterializationPlanBlockadeFixture()}
	first, err := BuildSelectionTrustedDestinationAdmissionBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedDestinationAdmissionBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("destination-admission blockade is nondeterministic")
	}
	var historicalInspect func([]byte, Options) (Result, error) = Inspect
	if historicalInspect == nil {
		t.Fatal("historical destination admission Inspect API missing")
	}
}
