package transitivemasterrequirements

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/transitivemasterreview"
)

func transitiveMasterRequirementsReviewBlockadeFixture() transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade {
	result := transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade{
		SchemaVersion:                transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = transitiveMasterRequirementsReviewPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeRequiresClosedReviewAndDeniesAuthority(t *testing.T) {
	upstream := transitiveMasterRequirementsReviewBlockadeFixture()
	inputs := SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeInputs{
		TransitiveMasterReviewBlockade: upstream,
	}
	result, err := BuildSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.TransitiveMasterReviewBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.ExternalMasterDependencyFrontierBlockadeBindingSHA256 != upstream.ExternalMasterDependencyFrontierBlockadeBindingSHA256 ||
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
		t.Fatal("upstream transitive-master-review lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsAuthorityOpen(result) {
		t.Fatal("transitive-master-requirements blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeIdentity(result) {
		t.Fatal("transitive-master-requirements blockade binding drifted")
	}
}

func TestSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeRejectsMissingDriftedOrAuthorityWidenedReviewPrerequisite(t *testing.T) {
	valid := transitiveMasterRequirementsReviewBlockadeFixture()
	for name, mutate := range map[string]func(*transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade){
		"missing": func(value *transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade) {
			*value = transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade{}
		},
		"binding": func(value *transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade) {
			value.Blocked = false
			value.BindingSHA256 = transitiveMasterRequirementsReviewPrerequisiteIdentity(*value)
		},
		"authority": func(value *transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade) {
			value.TransitiveMasterReviewAuthorized = true
			value.BindingSHA256 = transitiveMasterRequirementsReviewPrerequisiteIdentity(*value)
		},
		"lineage": func(value *transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade) {
			value.PluginDependencySurfaceBlockadeBindingSHA256 = ""
			value.BindingSHA256 = transitiveMasterRequirementsReviewPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade(
				SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeInputs{
					TransitiveMasterReviewBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted transitive-master-review blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeInputs{
		TransitiveMasterReviewBlockade: transitiveMasterRequirementsReviewBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened transitive-master-requirements blockade validated")
			}
		})
	}
}

func TestSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeIsDeterministicAndDoesNotReplaceHistoricalBuild(t *testing.T) {
	inputs := SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeInputs{
		TransitiveMasterReviewBlockade: transitiveMasterRequirementsReviewBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("transitive-master-requirements blockade is nondeterministic")
	}
	var historicalBuild func([]byte, Options) (Document, error) = Build
	if historicalBuild == nil {
		t.Fatal("historical transitivemasterrequirements Build API missing")
	}
}

func transitiveMasterRequirementsReviewPrerequisiteIdentity(result transitivemasterreview.SelectionTrustedExternalMasterDependencyFrontierTransitiveMasterReviewBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
