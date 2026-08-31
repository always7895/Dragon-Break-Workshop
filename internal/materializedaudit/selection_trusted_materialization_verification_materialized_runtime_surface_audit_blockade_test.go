package materializedaudit

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/executionpreflight"
	"skyrimmodops/supervisor/internal/materializationverify"
	"skyrimmodops/supervisor/internal/materializeexec"
)

func materializedRuntimeAuditExecutionPreflightFixture() executionpreflight.SelectionTrustedExecutionPreflightBlockade {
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
	result.BindingSHA256 = materializedRuntimeAuditJSONIdentityWithoutBinding(result)
	return result
}

func materializedRuntimeAuditExecutionBlockadeFixture(t *testing.T) materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockade {
	t.Helper()
	result, err := materializeexec.BuildSelectionTrustedExecutionPreflightMaterializationExecutionBlockade(
		materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockadeInputs{
			ExecutionPreflightBlockade: materializedRuntimeAuditExecutionPreflightFixture(),
		},
	)
	if err != nil {
		t.Fatal(err)
	}
	return result
}

func TestSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeRequiresClosedVerificationAndDeniesAuthority(t *testing.T) {
	upstream := materializedRuntimeAuditVerificationBlockadeFixture(t)
	inputs := SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeInputs{
		MaterializationVerificationBlockade: upstream,
	}
	result, err := BuildSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.MaterializationVerificationBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.MaterializationExecutionBlockadeBindingSHA256 != upstream.MaterializationExecutionBlockadeBindingSHA256 ||
		result.ExecutionPreflightBlockadeBindingSHA256 != upstream.ExecutionPreflightBlockadeBindingSHA256 ||
		result.DestinationAdmissionBlockadeBindingSHA256 != upstream.DestinationAdmissionBlockadeBindingSHA256 ||
		result.MaterializationPlanBlockadeBindingSHA256 != upstream.MaterializationPlanBlockadeBindingSHA256 ||
		result.StagingVerificationBindingSHA256 != upstream.StagingVerificationBindingSHA256 ||
		result.DownloadPlanDocumentSHA256 != upstream.DownloadPlanDocumentSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix {
		t.Fatal("upstream selection-trusted materialization-verification lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditAuthorityOpen(result) {
		t.Fatal("materialized runtime surface audit blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeIdentity(result) {
		t.Fatal("materialized runtime surface audit blockade binding drifted")
	}
}

func TestSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := materializedRuntimeAuditVerificationBlockadeFixture(t)
	for name, mutate := range map[string]func(*materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockade){
		"missing": func(value *materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockade) {
			*value = materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockade{}
		},
		"binding": func(value *materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockade) {
			value.Blocked = false
			value.BindingSHA256 = materializedRuntimeAuditJSONIdentityWithoutBinding(*value)
		},
		"authority": func(value *materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockade) {
			value.MaterializationVerificationAuthorized = true
			value.BindingSHA256 = materializedRuntimeAuditJSONIdentityWithoutBinding(*value)
		},
		"lineage": func(value *materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockade) {
			value.MaterializationExecutionBlockadeBindingSHA256 = ""
			value.BindingSHA256 = materializedRuntimeAuditJSONIdentityWithoutBinding(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade(
				SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeInputs{
					MaterializationVerificationBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted materialization-verification blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeInputs{
		MaterializationVerificationBlockade: materializedRuntimeAuditVerificationBlockadeFixture(t),
	}
	valid, err := BuildSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened materialized runtime surface audit blockade validated")
			}
		})
	}
}

func TestSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeIsDeterministicAndDoesNotReplaceHistoricalInspect(t *testing.T) {
	inputs := SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeInputs{
		MaterializationVerificationBlockade: materializedRuntimeAuditVerificationBlockadeFixture(t),
	}
	first, err := BuildSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("materialized runtime surface audit blockade is nondeterministic")
	}
	var historicalInspect func([]byte, []byte, Options) (Audit, error) = Inspect
	if historicalInspect == nil {
		t.Fatal("historical materializedaudit Inspect API missing")
	}
}

func materializedRuntimeAuditJSONIdentityWithoutBinding(value any) string {
	switch typed := value.(type) {
	case executionpreflight.SelectionTrustedExecutionPreflightBlockade:
		typed.BindingSHA256 = ""
		value = typed
	case materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockade:
		typed.BindingSHA256 = ""
		value = typed
	default:
		panic("unsupported identity type")
	}
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func materializedRuntimeAuditVerificationBlockadeFixture(t *testing.T) materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockade {
	t.Helper()
	result, err := materializationverify.BuildSelectionTrustedMaterializationExecutionMaterializationVerificationBlockade(
		materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeInputs{
			MaterializationExecutionBlockade: materializedRuntimeAuditExecutionBlockadeFixture(t),
		},
	)
	if err != nil {
		t.Fatal(err)
	}
	return result
}
