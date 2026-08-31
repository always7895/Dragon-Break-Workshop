package externalmasterrequirements

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/externalmasterreview"
)

func externalMasterRequirementsExternalMasterReviewBlockadeFixture() externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade {
	result := externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade{
		SchemaVersion:                externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = externalMasterRequirementsExternalMasterReviewPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeRequiresClosedReviewAndDeniesAuthority(t *testing.T) {
	upstream := externalMasterRequirementsExternalMasterReviewBlockadeFixture()
	inputs := SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeInputs{
		ExternalMasterReviewBlockade: upstream,
	}
	result, err := BuildSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.ExternalMasterReviewBlockadeBindingSHA256 != upstream.BindingSHA256 ||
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
	if result.SchemaVersion != SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedExternalMasterReviewExternalMasterRequirementsAuthorityOpen(result) {
		t.Fatal("external-master-requirements blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeIdentity(result) {
		t.Fatal("external-master-requirements blockade binding drifted")
	}
}

func TestSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := externalMasterRequirementsExternalMasterReviewBlockadeFixture()
	for name, mutate := range map[string]func(*externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade){
		"missing": func(value *externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade) {
			*value = externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade{}
		},
		"binding": func(value *externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade) {
			value.Blocked = false
			value.BindingSHA256 = externalMasterRequirementsExternalMasterReviewPrerequisiteIdentity(*value)
		},
		"authority": func(value *externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade) {
			value.ExternalMasterReviewAuthorized = true
			value.BindingSHA256 = externalMasterRequirementsExternalMasterReviewPrerequisiteIdentity(*value)
		},
		"lineage": func(value *externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade) {
			value.PluginDependencySurfaceBlockadeBindingSHA256 = ""
			value.BindingSHA256 = externalMasterRequirementsExternalMasterReviewPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade(
				SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeInputs{
					ExternalMasterReviewBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted external-master-review blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeInputs{
		ExternalMasterReviewBlockade: externalMasterRequirementsExternalMasterReviewBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened external-master-requirements blockade validated")
			}
		})
	}
}

func TestSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeIsDeterministicAndDoesNotReplaceHistoricalBuild(t *testing.T) {
	inputs := SelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockadeInputs{
		ExternalMasterReviewBlockade: externalMasterRequirementsExternalMasterReviewBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedExternalMasterReviewExternalMasterRequirementsBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("external-master-requirements blockade is nondeterministic")
	}
	var historicalBuild func([]byte, Options) (Document, error) = Build
	if historicalBuild == nil {
		t.Fatal("historical externalmasterrequirements Build API missing")
	}
}

func externalMasterRequirementsExternalMasterReviewPrerequisiteIdentity(result externalmasterreview.SelectionTrustedPluginDependencySurfaceExternalMasterReviewBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
