package verifiedmastersourceset

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/transitivemastersourceverify"
)

func transitiveMasterSourceVerificationSourceBindingBlockadeFixture() transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade {
	result := transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade{
		SchemaVersion:                transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = transitiveMasterSourceVerificationSourceBindingPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := transitiveMasterSourceVerificationSourceBindingBlockadeFixture()
	inputs := SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeInputs{
		TransitiveMasterSourceVerificationBlockade: upstream,
	}
	result, err := BuildSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	for _, pair := range [][2]string{
		{result.TransitiveMasterSourceVerificationBlockadeBindingSHA256, upstream.BindingSHA256},
		{result.TransitiveMasterSourceBindingBlockadeBindingSHA256, upstream.TransitiveMasterSourceBindingBlockadeBindingSHA256},
		{result.TransitiveMasterRequirementsBlockadeBindingSHA256, upstream.TransitiveMasterRequirementsBlockadeBindingSHA256},
		{result.TransitiveMasterReviewBlockadeBindingSHA256, upstream.TransitiveMasterReviewBlockadeBindingSHA256},
		{result.ExternalMasterDependencyFrontierBlockadeBindingSHA256, upstream.ExternalMasterDependencyFrontierBlockadeBindingSHA256},
		{result.ExternalMasterSourceVerificationBlockadeBindingSHA256, upstream.ExternalMasterSourceVerificationBlockadeBindingSHA256},
		{result.ExternalMasterSourceBindingBlockadeBindingSHA256, upstream.ExternalMasterSourceBindingBlockadeBindingSHA256},
		{result.ExternalMasterRequirementsBlockadeBindingSHA256, upstream.ExternalMasterRequirementsBlockadeBindingSHA256},
		{result.ExternalMasterReviewBlockadeBindingSHA256, upstream.ExternalMasterReviewBlockadeBindingSHA256},
		{result.PluginDependencySurfaceBlockadeBindingSHA256, upstream.PluginDependencySurfaceBlockadeBindingSHA256},
		{result.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256, upstream.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256},
		{result.SelectionTrustedPlanBindingSHA256, upstream.SelectionTrustedPlanBindingSHA256},
		{result.AdaptiveTrustedPlanBindingSHA256, upstream.AdaptiveTrustedPlanBindingSHA256},
		{result.SelectionTrustedManifestBindingSHA256, upstream.SelectionTrustedManifestBindingSHA256},
		{result.AdaptiveManifestBindingSHA256, upstream.AdaptiveManifestBindingSHA256},
		{result.FileSelectionEvidenceTrustBindingSHA256, upstream.FileSelectionEvidenceTrustBindingSHA256},
		{result.LinkResolutionTrustBindingSHA256, upstream.LinkResolutionTrustBindingSHA256},
		{result.DownloadPlanDocumentSHA256, upstream.DownloadPlanDocumentSHA256},
		{result.DownloadPlanSHA256, upstream.DownloadPlanSHA256},
	} {
		if pair[0] != pair[1] {
			t.Fatal("upstream transitive-master-source-binding lineage was not preserved")
		}
	}
	if result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetAuthorityOpen(result) {
		t.Fatal("transitive-master-source-verification blockade widened authority or drifted")
	}
	if result.BindingSHA256 != selectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeIdentity(result) {
		t.Fatal("transitive-master-source-verification blockade binding drifted")
	}
}

func TestSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := transitiveMasterSourceVerificationSourceBindingBlockadeFixture()
	for name, mutate := range map[string]func(*transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade){
		"missing": func(value *transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade) {
			*value = transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade{}
		},
		"binding": func(value *transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade) {
			value.Blocked = false
			value.BindingSHA256 = transitiveMasterSourceVerificationSourceBindingPrerequisiteIdentity(*value)
		},
		"authority": func(value *transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade) {
			value.StagedSourceBytesVerificationAuthorized = true
			value.BindingSHA256 = transitiveMasterSourceVerificationSourceBindingPrerequisiteIdentity(*value)
		},
		"lineage": func(value *transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade) {
			value.TransitiveMasterRequirementsBlockadeBindingSHA256 = ""
			value.BindingSHA256 = transitiveMasterSourceVerificationSourceBindingPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade(
				SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeInputs{
					TransitiveMasterSourceVerificationBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted transitive-master-source-binding blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeInputs{
		TransitiveMasterSourceVerificationBlockade: transitiveMasterSourceVerificationSourceBindingBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade(inputs)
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
			reflect.ValueOf(&candidate).Elem().FieldByName(name).SetBool(true)
			candidate.BindingSHA256 = selectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened transitive-master-source-verification blockade validated")
			}
		})
	}
}

func TestSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeInputs{
		TransitiveMasterSourceVerificationBlockade: transitiveMasterSourceVerificationSourceBindingBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("transitive-master-source-verification blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade{}) {
		t.Fatal("operational verification input surface was introduced")
	}
	var historicalBuild func([]byte, []byte, []byte, Options) (Document, error) = Build
	if historicalBuild == nil {
		t.Fatal("historical verifiedmastersourceset Build API missing")
	}
}

func transitiveMasterSourceVerificationSourceBindingPrerequisiteIdentity(result transitivemastersourceverify.SelectionTrustedTransitiveMasterSourceBindingTransitiveMasterSourceVerificationBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
