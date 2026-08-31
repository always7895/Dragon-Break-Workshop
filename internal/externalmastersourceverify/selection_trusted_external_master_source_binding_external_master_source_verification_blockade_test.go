package externalmastersourceverify

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/externalmastersourcebinding"
)

func externalMasterSourceVerificationExternalMasterSourceBindingBlockadeFixture() externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade {
	result := externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade{
		SchemaVersion:                externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = externalMasterSourceVerificationExternalMasterSourceBindingPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := externalMasterSourceVerificationExternalMasterSourceBindingBlockadeFixture()
	inputs := SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeInputs{
		ExternalMasterSourceBindingBlockade: upstream,
	}
	result, err := BuildSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.ExternalMasterSourceBindingBlockadeBindingSHA256 != upstream.BindingSHA256 ||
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
		t.Fatal("upstream selection-trusted external-master-source-binding lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationAuthorityOpen(result) {
		t.Fatal("external-master-source-verification blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeIdentity(result) {
		t.Fatal("external-master-source-verification blockade binding drifted")
	}
}

func TestSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := externalMasterSourceVerificationExternalMasterSourceBindingBlockadeFixture()
	for name, mutate := range map[string]func(*externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade){
		"missing": func(value *externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade) {
			*value = externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade{}
		},
		"binding": func(value *externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade) {
			value.Blocked = false
			value.BindingSHA256 = externalMasterSourceVerificationExternalMasterSourceBindingPrerequisiteIdentity(*value)
		},
		"authority": func(value *externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade) {
			value.ExternalMasterSourceBindingAuthorized = true
			value.BindingSHA256 = externalMasterSourceVerificationExternalMasterSourceBindingPrerequisiteIdentity(*value)
		},
		"lineage": func(value *externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade) {
			value.PluginDependencySurfaceBlockadeBindingSHA256 = ""
			value.BindingSHA256 = externalMasterSourceVerificationExternalMasterSourceBindingPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade(
				SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeInputs{
					ExternalMasterSourceBindingBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted external-master-source-binding blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeInputs{
		ExternalMasterSourceBindingBlockade: externalMasterSourceVerificationExternalMasterSourceBindingBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened external-master-source-verification blockade validated")
			}
		})
	}
}

func TestSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeIsDeterministicAndDoesNotReplaceHistoricalBuild(t *testing.T) {
	inputs := SelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockadeInputs{
		ExternalMasterSourceBindingBlockade: externalMasterSourceVerificationExternalMasterSourceBindingBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedExternalMasterSourceBindingExternalMasterSourceVerificationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("external-master-source-verification blockade is nondeterministic")
	}
	var historicalVerify func([]byte, Options) (Document, error) = Verify
	if historicalVerify == nil {
		t.Fatal("historical externalmastersourceverify Verify API missing")
	}
}

func externalMasterSourceVerificationExternalMasterSourceBindingPrerequisiteIdentity(result externalmastersourcebinding.SelectionTrustedExternalMasterRequirementsExternalMasterSourceBindingBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
