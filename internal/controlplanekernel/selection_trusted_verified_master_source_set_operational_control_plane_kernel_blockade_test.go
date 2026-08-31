package controlplanekernel

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/verifiedmastersourceset"
)

func verifiedMasterSourceSetBlockadeFixture() verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade {
	result := verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade{
		SchemaVersion:                verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = verifiedMasterSourceSetPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := verifiedMasterSourceSetBlockadeFixture()
	inputs := SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeInputs{
		VerifiedMasterSourceSetBlockade: upstream,
	}
	result, err := BuildSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	for _, pair := range [][2]string{
		{result.VerifiedMasterSourceSetBlockadeBindingSHA256, upstream.BindingSHA256},
		{result.TransitiveMasterSourceVerificationBlockadeBindingSHA256, upstream.TransitiveMasterSourceVerificationBlockadeBindingSHA256},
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
			t.Fatal("upstream verified-master-source-set lineage was not preserved")
		}
	}
	if result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelAuthorityOpen(result) {
		t.Fatal("operational-control-plane-kernel blockade widened authority or drifted")
	}
	if result.BindingSHA256 != selectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeIdentity(result) {
		t.Fatal("operational-control-plane-kernel blockade binding drifted")
	}
}

func TestSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := verifiedMasterSourceSetBlockadeFixture()
	for name, mutate := range map[string]func(*verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade){
		"missing": func(value *verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade) {
			*value = verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade{}
		},
		"binding": func(value *verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade) {
			value.Blocked = false
			value.BindingSHA256 = verifiedMasterSourceSetPrerequisiteIdentity(*value)
		},
		"authority": func(value *verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade) {
			value.VerifiedMasterSourceSetBuildAuthorized = true
			value.BindingSHA256 = verifiedMasterSourceSetPrerequisiteIdentity(*value)
		},
		"lineage": func(value *verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade) {
			value.TransitiveMasterRequirementsBlockadeBindingSHA256 = ""
			value.BindingSHA256 = verifiedMasterSourceSetPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade(
				SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeInputs{
					VerifiedMasterSourceSetBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted verified-master-source-set blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeInputs{
		VerifiedMasterSourceSetBlockade: verifiedMasterSourceSetBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened operational-control-plane-kernel blockade validated")
			}
		})
	}
}

func TestSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeInputs{
		VerifiedMasterSourceSetBlockade: verifiedMasterSourceSetBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("operational-control-plane-kernel blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade{}) {
		t.Fatal("operational control-plane input surface was introduced")
	}
	var historicalBuild func([]byte, []byte, Options) (Decision, error) = Build
	if historicalBuild == nil {
		t.Fatal("historical controlplanekernel Build API missing")
	}
}

func verifiedMasterSourceSetPrerequisiteIdentity(result verifiedmastersourceset.SelectionTrustedTransitiveMasterSourceVerificationVerifiedMasterSourceSetBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
