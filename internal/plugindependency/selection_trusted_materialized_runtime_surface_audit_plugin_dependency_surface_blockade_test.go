package plugindependency

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/executionpreflight"
	"skyrimmodops/supervisor/internal/materializationverify"
	"skyrimmodops/supervisor/internal/materializedaudit"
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
	result.BindingSHA256 = pluginDependencySurfaceJSONIdentityWithoutBinding(result)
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

func TestSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeRequiresClosedVerificationAndDeniesAuthority(t *testing.T) {
	upstream := pluginDependencySurfaceMaterializedRuntimeAuditBlockadeFixture(t)
	inputs := SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeInputs{
		MaterializedRuntimeSurfaceAuditBlockade: upstream,
	}
	result, err := BuildSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.MaterializationVerificationBlockadeBindingSHA256 != upstream.MaterializationVerificationBlockadeBindingSHA256 ||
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
	if result.SchemaVersion != SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceAuthorityOpen(result) {
		t.Fatal("materialized runtime surface audit blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeIdentity(result) {
		t.Fatal("materialized runtime surface audit blockade binding drifted")
	}
}

func TestSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := pluginDependencySurfaceMaterializedRuntimeAuditBlockadeFixture(t)
	for name, mutate := range map[string]func(*materializedaudit.SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade){
		"missing": func(value *materializedaudit.SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade) {
			*value = materializedaudit.SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade{}
		},
		"binding": func(value *materializedaudit.SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *materializedaudit.SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade) {
			value.Blocked = false
			value.BindingSHA256 = pluginDependencySurfaceJSONIdentityWithoutBinding(*value)
		},
		"authority": func(value *materializedaudit.SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade) {
			value.MaterializationVerificationAuthorized = true
			value.BindingSHA256 = pluginDependencySurfaceJSONIdentityWithoutBinding(*value)
		},
		"lineage": func(value *materializedaudit.SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade) {
			value.MaterializationExecutionBlockadeBindingSHA256 = ""
			value.BindingSHA256 = pluginDependencySurfaceJSONIdentityWithoutBinding(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade(
				SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeInputs{
					MaterializedRuntimeSurfaceAuditBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted materialized runtime surface audit blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeInputs{
		MaterializedRuntimeSurfaceAuditBlockade: pluginDependencySurfaceMaterializedRuntimeAuditBlockadeFixture(t),
	}
	valid, err := BuildSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened plugin dependency surface blockade validated")
			}
		})
	}
}

func TestSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeIsDeterministicAndDoesNotReplaceHistoricalInspect(t *testing.T) {
	inputs := SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeInputs{
		MaterializedRuntimeSurfaceAuditBlockade: pluginDependencySurfaceMaterializedRuntimeAuditBlockadeFixture(t),
	}
	first, err := BuildSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("plugin dependency surface blockade is nondeterministic")
	}
	var historicalInspect func([]byte, Options) (Surface, error) = Inspect
	if historicalInspect == nil {
		t.Fatal("historical plugindependency Inspect API missing")
	}
}

func pluginDependencySurfaceJSONIdentityWithoutBinding(value any) string {
	switch typed := value.(type) {
	case executionpreflight.SelectionTrustedExecutionPreflightBlockade:
		typed.BindingSHA256 = ""
		value = typed
	case materializationverify.SelectionTrustedMaterializationExecutionMaterializationVerificationBlockade:
		typed.BindingSHA256 = ""
		value = typed
	case materializedaudit.SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade:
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

func pluginDependencySurfaceMaterializedRuntimeAuditBlockadeFixture(t *testing.T) materializedaudit.SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade {
	t.Helper()
	result, err := materializedaudit.BuildSelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockade(
		materializedaudit.SelectionTrustedMaterializationVerificationMaterializedRuntimeSurfaceAuditBlockadeInputs{
			MaterializationVerificationBlockade: materializedRuntimeAuditVerificationBlockadeFixture(t),
		},
	)
	if err != nil {
		t.Fatal(err)
	}
	return result
}
