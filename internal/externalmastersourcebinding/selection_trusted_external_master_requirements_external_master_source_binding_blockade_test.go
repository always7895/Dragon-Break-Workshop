package externalmastersourcebinding

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/externalmasterrequirements"
)

func externalMasterSourceBindingExternalMasterRequirementsBlockadeFixture() externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade {
	result := externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade{
		SchemaVersion:                externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = externalMasterSourceBindingExternalMasterRequirementsPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeRequiresClosedReviewAndDeniesAuthority(t *testing.T) {
	upstream := externalMasterSourceBindingExternalMasterRequirementsBlockadeFixture()
	inputs := SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeInputs{
		ExternalMasterRequirementsBlockade: upstream,
	}
	result, err := BuildSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.ExternalMasterRequirementsBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.ExternalMasterReviewBlockadeBindingSHA256 != upstream.ExternalMasterReviewBlockadeBindingSHA256 ||
		result.PluginDependencySurfaceBlockadeBindingSHA256 != upstream.PluginDependencySurfaceBlockadeBindingSHA256 ||
		result.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256 != upstream.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256 ||
		result.SelectionTrustedPlanBindingSHA256 != upstream.SelectionTrustedPlanBindingSHA256 ||
		result.AdaptiveTrustedPlanBindingSHA256 != upstream.AdaptiveTrustedPlanBindingSHA256 ||
		result.SelectionTrustedManifestBindingSHA256 != upstream.SelectionTrustedManifestBindingSHA256 ||
		result.AdaptiveManifestBindingSHA256 != upstream.AdaptiveManifestBindingSHA256 ||
		result.FileSelectionEvidenceTrustBindingSHA256 != upstream.FileSelectionEvidenceTrustBindingSHA256 ||
		result.LinkResolutionTrustBindingSHA256 != upstream.LinkResolutionTrustBindingSHA256 ||
		result.DownloadPlanDocumentSHA256 != upstream.DownloadPlanDocumentSHA256 ||
		result.DownloadPlanSHA256 != upstream.DownloadPlanSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix {
		t.Fatal("upstream selection-trusted external-master-review lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedExternalMasterRequirementsExternalMasterSourceBindingAuthorityOpen(result) {
		t.Fatal("external-master-source-binding blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeIdentity(result) {
		t.Fatal("external-master-source-binding blockade binding drifted")
	}
}

func TestSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := externalMasterSourceBindingExternalMasterRequirementsBlockadeFixture()
	for name, mutate := range map[string]func(*externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade){
		"missing": func(value *externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade) {
			*value = externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade{}
		},
		"binding": func(value *externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade) {
			value.Blocked = false
			value.BindingSHA256 = externalMasterSourceBindingExternalMasterRequirementsPrerequisiteIdentity(*value)
		},
		"authority": func(value *externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade) {
			value.ExternalMasterReviewAuthorized = true
			value.BindingSHA256 = externalMasterSourceBindingExternalMasterRequirementsPrerequisiteIdentity(*value)
		},
		"lineage": func(value *externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade) {
			value.PluginDependencySurfaceBlockadeBindingSHA256 = ""
			value.BindingSHA256 = externalMasterSourceBindingExternalMasterRequirementsPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade(
				SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeInputs{
					ExternalMasterRequirementsBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted external-master-requirements blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeInputs{
		ExternalMasterRequirementsBlockade: externalMasterSourceBindingExternalMasterRequirementsBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened external-master-source-binding blockade validated")
			}
		})
	}
}

func TestSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeIsDeterministicAndDoesNotReplaceHistoricalBuild(t *testing.T) {
	inputs := SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeInputs{
		ExternalMasterRequirementsBlockade: externalMasterSourceBindingExternalMasterRequirementsBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("external-master-source-binding blockade is nondeterministic")
	}
	var historicalBuild func([]byte, []byte, Options) (Document, error) = Build
	if historicalBuild == nil {
		t.Fatal("historical externalmastersourcebinding Build API missing")
	}
}

func externalMasterSourceBindingExternalMasterRequirementsPrerequisiteIdentity(result externalmasterrequirements.SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
