package workproductindex

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/controlplanekernel"
)

func operationalControlPlaneKernelBlockadeFixture() controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade {
	result := controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade{
		SchemaVersion:                controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = operationalControlPlaneKernelPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := operationalControlPlaneKernelBlockadeFixture()
	inputs := SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeInputs{
		OperationalControlPlaneKernelBlockade: upstream,
	}
	result, err := BuildSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	for _, pair := range [][2]string{
		{result.OperationalControlPlaneKernelBlockadeBindingSHA256, upstream.BindingSHA256},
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
			t.Fatal("upstream operational-control-plane-kernel lineage was not preserved")
		}
	}
	if result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexAuthorityOpen(result) {
		t.Fatal("work-product-evidence-index blockade widened authority or drifted")
	}
	if result.BindingSHA256 != selectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeIdentity(result) {
		t.Fatal("work-product-evidence-index blockade binding drifted")
	}
}

func TestSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := operationalControlPlaneKernelBlockadeFixture()
	for name, mutate := range map[string]func(*controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade){
		"missing": func(value *controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade) {
			*value = controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade{}
		},
		"binding": func(value *controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade) {
			value.Blocked = false
			value.BindingSHA256 = operationalControlPlaneKernelPrerequisiteIdentity(*value)
		},
		"authority": func(value *controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade) {
			value.ControlPlaneDecisionBuildAuthorized = true
			value.BindingSHA256 = operationalControlPlaneKernelPrerequisiteIdentity(*value)
		},
		"lineage": func(value *controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade) {
			value.TransitiveMasterRequirementsBlockadeBindingSHA256 = ""
			value.BindingSHA256 = operationalControlPlaneKernelPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade(
				SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeInputs{
					OperationalControlPlaneKernelBlockade: candidate,
				},
			); err == nil {
				t.Fatal("drifted operational-control-plane-kernel blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeInputs{
		OperationalControlPlaneKernelBlockade: operationalControlPlaneKernelBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened work-product-evidence-index blockade validated")
			}
		})
	}
}

func TestSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeInputs{
		OperationalControlPlaneKernelBlockade: operationalControlPlaneKernelBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("work-product-evidence-index blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade{}) {
		t.Fatal("work-product/evidence operational input surface was introduced")
	}
	var historicalBuild func([]byte) (IndexDocument, error) = BuildBytes
	if historicalBuild == nil {
		t.Fatal("historical workproductindex BuildBytes API missing")
	}
}

func operationalControlPlaneKernelPrerequisiteIdentity(result controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
