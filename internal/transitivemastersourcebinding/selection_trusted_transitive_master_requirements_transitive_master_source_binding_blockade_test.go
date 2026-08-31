package transitivemastersourcebinding

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/transitivemasterrequirements"
)

func transitiveMasterSourceBindingRequirementsBlockadeFixture() transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade {
	result := transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade{
		SchemaVersion:                transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = transitiveMasterSourceBindingRequirementsPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeRequiresClosedReviewAndDeniesAuthority(t *testing.T) {
	upstream := transitiveMasterSourceBindingRequirementsBlockadeFixture()
	inputs := SelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeInputs{
		TransitiveMasterRequirementsBlockade: upstream,
	}
	result, err := BuildSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.TransitiveMasterRequirementsBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.TransitiveMasterReviewBlockadeBindingSHA256 != upstream.TransitiveMasterReviewBlockadeBindingSHA256 ||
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
		t.Fatal("upstream transitive-master-requirements lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingAuthorityOpen(result) {
		t.Fatal("transitive-master-source-binding blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeIdentity(result) {
		t.Fatal("transitive-master-source-binding blockade binding drifted")
	}
}

func TestSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeRejectsMissingDriftedOrAuthorityWidenedReviewPrerequisite(t *testing.T) {
	valid := transitiveMasterSourceBindingRequirementsBlockadeFixture()
	for name, mutate := range map[string]func(*transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade){
		"missing": func(value *transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade) {
			*value = transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade{}
		},
		"binding": func(value *transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade) {
			value.Blocked = false
			value.BindingSHA256 = transitiveMasterSourceBindingRequirementsPrerequisiteIdentity(*value)
		},
		"authority": func(value *transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade) {
			value.TransitiveMasterRequirementsAuthorized = true
			value.BindingSHA256 = transitiveMasterSourceBindingRequirementsPrerequisiteIdentity(*value)
		},
		"lineage": func(value *transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade) {
			value.PluginDependencySurfaceBlockadeBindingSHA256 = ""
			value.BindingSHA256 = transitiveMasterSourceBindingRequirementsPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockade(
				SelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeInputs{
					TransitiveMasterRequirementsBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted transitive-master-requirements blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeInputs{
		TransitiveMasterRequirementsBlockade: transitiveMasterSourceBindingRequirementsBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened transitive-master-source-binding blockade validated")
			}
		})
	}
}

func TestSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeIsDeterministicAndDoesNotReplaceHistoricalBuild(t *testing.T) {
	inputs := SelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockadeInputs{
		TransitiveMasterRequirementsBlockade: transitiveMasterSourceBindingRequirementsBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedTransitiveMasterRequirementsTransitiveMasterSourceBindingBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("transitive-master-source-binding blockade is nondeterministic")
	}
	var historicalBuild func([]byte, []byte, Options) (Document, error) = Build
	if historicalBuild == nil {
		t.Fatal("historical transitivemastersourcebinding Build API missing")
	}
}

func transitiveMasterSourceBindingRequirementsPrerequisiteIdentity(result transitivemasterrequirements.SelectionTrustedTransitiveMasterReviewTransitiveMasterRequirementsBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
