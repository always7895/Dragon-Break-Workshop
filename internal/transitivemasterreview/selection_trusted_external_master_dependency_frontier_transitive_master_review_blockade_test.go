package transitivemasterreview

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
)

func transitiveMasterReviewDependencyFrontierBlockadeFixture() externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade {
	result := externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade{
		SchemaVersion:                externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = transitiveMasterReviewDependencyFrontierPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeRequiresClosedFrontierAndDeniesAuthority(t *testing.T) {
	upstream := transitiveMasterReviewDependencyFrontierBlockadeFixture()
	inputs := SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeInputs{
		ExternalMasterDependencyFrontierBlockade: upstream,
	}
	result, err := BuildSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.ExternalMasterDependencyFrontierBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.ExternalMasterSourceVerificationBlockadeBindingSHA256 != upstream.ExternalMasterSourceVerificationBlockadeBindingSHA256 ||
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
		t.Fatal("upstream external-master-dependency-frontier lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewAuthorityOpen(result) {
		t.Fatal("transitive-master-review blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeIdentity(result) {
		t.Fatal("transitive-master-review blockade binding drifted")
	}
}

func TestSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := transitiveMasterReviewDependencyFrontierBlockadeFixture()
	for name, mutate := range map[string]func(*externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade){
		"missing": func(value *externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade) {
			*value = externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade{}
		},
		"binding": func(value *externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade) {
			value.Blocked = false
			value.BindingSHA256 = transitiveMasterReviewDependencyFrontierPrerequisiteIdentity(*value)
		},
		"authority": func(value *externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade) {
			value.ExternalMasterDependencyFrontierAuthorized = true
			value.BindingSHA256 = transitiveMasterReviewDependencyFrontierPrerequisiteIdentity(*value)
		},
		"lineage": func(value *externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade) {
			value.PluginDependencySurfaceBlockadeBindingSHA256 = ""
			value.BindingSHA256 = transitiveMasterReviewDependencyFrontierPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade(
				SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeInputs{
					ExternalMasterDependencyFrontierBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted external-master-dependency-frontier blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeInputs{
		ExternalMasterDependencyFrontierBlockade: transitiveMasterReviewDependencyFrontierBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened transitive-master-review blockade validated")
			}
		})
	}
}

func TestSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeIsDeterministicAndDoesNotReplaceHistoricalBuild(t *testing.T) {
	inputs := SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeInputs{
		ExternalMasterDependencyFrontierBlockade: transitiveMasterReviewDependencyFrontierBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("transitive-master-review blockade is nondeterministic")
	}
	var historicalBuild func([]byte, []byte, Options) (Document, error) = Build
	if historicalBuild == nil {
		t.Fatal("historical transitivemasterreview Build API missing")
	}
}

func transitiveMasterReviewDependencyFrontierPrerequisiteIdentity(result externalmasterdependencyfrontier.SelectionTrustedExternalMasterSourceVerificationExternalMasterDependencyFrontierBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
