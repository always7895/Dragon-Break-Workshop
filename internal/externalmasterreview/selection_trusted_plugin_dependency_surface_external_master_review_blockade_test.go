package externalmasterreview

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/plugindependency"
)

func externalMasterReviewPluginDependencySurfaceBlockadeFixture() plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade {
	hash := strings.Repeat("A", 64)
	result := plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade{
		SchemaVersion: plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeSchemaVersion,
		MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256: hash,
		MaterializationVerificationBlockadeBindingSHA256:     hash,
		MaterializationExecutionBlockadeBindingSHA256:        hash,
		ExecutionPreflightBlockadeBindingSHA256:              hash,
		DestinationAdmissionBlockadeBindingSHA256:            hash,
		MaterializationPlanBlockadeBindingSHA256:             hash,
		LayoutPreflightBlockadeBindingSHA256:                 hash,
		LayoutResolutionBlockadeBindingSHA256:                hash,
		StaticLayoutBlockadeBindingSHA256:                    hash,
		PayloadAdmissionBlockadeBindingSHA256:                hash,
		StagedContentInventoryBindingSHA256:                  hash,
		StagingVerificationBindingSHA256:                     hash,
		QuarantineExtractionBindingSHA256:                    hash,
		QuarantineVerificationBindingSHA256:                  hash,
		DownloadExecutionBlockadeBindingSHA256:               hash,
		SelectionTrustedPlanBindingSHA256:                    hash,
		AdaptiveTrustedPlanBindingSHA256:                     hash,
		SelectionTrustedManifestBindingSHA256:                hash,
		AdaptiveManifestBindingSHA256:                        hash,
		FileSelectionEvidenceTrustBindingSHA256:              hash,
		AcquisitionManifestDocumentSHA256:                    hash,
		LinkResolutionTrustBindingSHA256:                     hash,
		LinkResolutionDocumentSHA256:                         hash,
		DownloadPlanDocumentSHA256:                           hash,
		DownloadPlanSHA256:                                   hash,
		ManifestEvaluationUnix:                               1_800_000_000,
		LinkResolutionEvaluationUnix:                         1_800_000_001,
		DevelopmentOnly:                                      true,
		PlanningOnly:                                         true,
		ReadOnly:                                             true,
		Blocked:                                              true,
		BlockReason:                                          plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockadeReason,
	}
	result.BindingSHA256 = externalMasterReviewPluginDependencySurfacePrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeRequiresClosedPluginDependencySurfaceAndDeniesAuthority(t *testing.T) {
	upstream := externalMasterReviewPluginDependencySurfaceBlockadeFixture()
	inputs := SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeInputs{
		PluginDependencySurfaceBlockade: upstream,
	}
	result, err := BuildSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.PluginDependencySurfaceBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256 != upstream.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256 ||
		result.MaterializationVerificationBlockadeBindingSHA256 != upstream.MaterializationVerificationBlockadeBindingSHA256 ||
		result.MaterializationExecutionBlockadeBindingSHA256 != upstream.MaterializationExecutionBlockadeBindingSHA256 ||
		result.ExecutionPreflightBlockadeBindingSHA256 != upstream.ExecutionPreflightBlockadeBindingSHA256 ||
		result.DestinationAdmissionBlockadeBindingSHA256 != upstream.DestinationAdmissionBlockadeBindingSHA256 ||
		result.MaterializationPlanBlockadeBindingSHA256 != upstream.MaterializationPlanBlockadeBindingSHA256 ||
		result.StagingVerificationBindingSHA256 != upstream.StagingVerificationBindingSHA256 ||
		result.DownloadPlanDocumentSHA256 != upstream.DownloadPlanDocumentSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix {
		t.Fatal("upstream selection-trusted plugin-dependency-surface lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedPluginDependencySurfaceExternalMasterReviewAuthorityOpen(result) {
		t.Fatal("external-master-review blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeIdentity(result) {
		t.Fatal("external-master-review blockade binding drifted")
	}
}

func TestSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := externalMasterReviewPluginDependencySurfaceBlockadeFixture()
	for name, mutate := range map[string]func(*plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade){
		"missing": func(value *plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade) {
			*value = plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade{}
		},
		"binding": func(value *plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade) {
			value.Blocked = false
			value.BindingSHA256 = externalMasterReviewPluginDependencySurfacePrerequisiteIdentity(*value)
		},
		"authority": func(value *plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade) {
			value.PluginDependencySurfaceAuditAuthorized = true
			value.BindingSHA256 = externalMasterReviewPluginDependencySurfacePrerequisiteIdentity(*value)
		},
		"lineage": func(value *plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade) {
			value.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256 = ""
			value.BindingSHA256 = externalMasterReviewPluginDependencySurfacePrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade(
				SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeInputs{
					PluginDependencySurfaceBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted plugin-dependency-surface blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeInputs{
		PluginDependencySurfaceBlockade: externalMasterReviewPluginDependencySurfaceBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened external-master-review blockade validated")
			}
		})
	}
}

func TestSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeIsDeterministicAndDoesNotReplaceHistoricalBuild(t *testing.T) {
	inputs := SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeInputs{
		PluginDependencySurfaceBlockade: externalMasterReviewPluginDependencySurfaceBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("external-master-review blockade is nondeterministic")
	}
	var historicalBuild func([]byte, []byte, Options) (Document, error) = Build
	if historicalBuild == nil {
		t.Fatal("historical externalmasterreview Build API missing")
	}
}

func externalMasterReviewPluginDependencySurfacePrerequisiteIdentity(result plugindependency.SelectionTrustedMaterializedRuntimeSurfaceAuditPluginDependencySurfaceBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
