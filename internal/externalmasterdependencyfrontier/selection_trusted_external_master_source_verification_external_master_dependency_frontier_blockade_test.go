package externalmasterdependencyfrontier

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/externalmastersourceverify"
)

func externalMasterDependencyFrontierExternalMasterSourceVerificationBlockadeFixture() externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade {
	result := externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade{
		SchemaVersion:                externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = externalMasterDependencyFrontierExternalMasterSourceVerificationPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeRequiresClosedVerificationAndDeniesAuthority(t *testing.T) {
	upstream := externalMasterDependencyFrontierExternalMasterSourceVerificationBlockadeFixture()
	inputs := SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeInputs{
		ExternalMasterSourceVerificationBlockade: upstream,
	}
	result, err := BuildSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.ExternalMasterSourceVerificationBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.ExternalMasterSourceBindingBlockadeBindingSHA256 != upstream.ExternalMasterSourceBindingBlockadeBindingSHA256 ||
		result.ExternalMasterRequirementsBlockadeBindingSHA256 != upstream.ExternalMasterRequirementsBlockadeBindingSHA256 ||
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
		t.Fatal("upstream selection-trusted external-master-source-verification lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierAuthorityOpen(result) {
		t.Fatal("external-master-dependency-frontier blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeIdentity(result) {
		t.Fatal("external-master-dependency-frontier blockade binding drifted")
	}
}

func TestSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := externalMasterDependencyFrontierExternalMasterSourceVerificationBlockadeFixture()
	for name, mutate := range map[string]func(*externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade){
		"missing": func(value *externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade) {
			*value = externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade{}
		},
		"binding": func(value *externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade) {
			value.Blocked = false
			value.BindingSHA256 = externalMasterDependencyFrontierExternalMasterSourceVerificationPrerequisiteIdentity(*value)
		},
		"authority": func(value *externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade) {
			value.ExternalMasterSourceVerificationAuthorized = true
			value.BindingSHA256 = externalMasterDependencyFrontierExternalMasterSourceVerificationPrerequisiteIdentity(*value)
		},
		"lineage": func(value *externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade) {
			value.PluginDependencySurfaceBlockadeBindingSHA256 = ""
			value.BindingSHA256 = externalMasterDependencyFrontierExternalMasterSourceVerificationPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade(
				SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeInputs{
					ExternalMasterSourceVerificationBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted external-master-source-verification blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeInputs{
		ExternalMasterSourceVerificationBlockade: externalMasterDependencyFrontierExternalMasterSourceVerificationBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened external-master-dependency-frontier blockade validated")
			}
		})
	}
}

func TestSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeIsDeterministicAndDoesNotReplaceHistoricalBuild(t *testing.T) {
	inputs := SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeInputs{
		ExternalMasterSourceVerificationBlockade: externalMasterDependencyFrontierExternalMasterSourceVerificationBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("external-master-dependency-frontier blockade is nondeterministic")
	}
	var historicalInspect func([]byte, Options) (Document, error) = Inspect
	if historicalInspect == nil {
		t.Fatal("historical externalmasterdependencyfrontier Inspect API missing")
	}
}

func externalMasterDependencyFrontierExternalMasterSourceVerificationPrerequisiteIdentity(result externalmastersourceverify.SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
