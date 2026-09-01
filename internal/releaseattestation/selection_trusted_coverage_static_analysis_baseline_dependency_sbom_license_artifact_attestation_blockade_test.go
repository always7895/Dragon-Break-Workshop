package releaseattestation

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/coveragebaseline"
)

func selectionTrustedCoverageStaticAnalysisBaselineBlockadeFixture() coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade {
	result := coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade{
		SchemaVersion:                coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = dependencySBOMLicenseArtifactAttestationPrerequisiteIdentity(result)
	return result
}

func TestSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := selectionTrustedCoverageStaticAnalysisBaselineBlockadeFixture()
	inputs := SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeInputs{CoverageStaticAnalysisBaselineBlockade: upstream}
	result, err := BuildSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.CoverageStaticAnalysisBaselineBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.BranchEvidenceRetentionPlanBlockadeBindingSHA256 != upstream.BranchEvidenceRetentionPlanBlockadeBindingSHA256 ||
		result.WorkProductEvidenceIndexBlockadeBindingSHA256 != upstream.WorkProductEvidenceIndexBlockadeBindingSHA256 ||
		result.OperationalControlPlaneKernelBlockadeBindingSHA256 != upstream.OperationalControlPlaneKernelBlockadeBindingSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationAuthorityOpen(result) {
		t.Fatal("dependency-SBOM-license-artifact-attestation blockade widened authority or drifted")
	}
	if result.BindingSHA256 != selectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeIdentity(result) {
		t.Fatal("dependency-SBOM-license-artifact-attestation blockade binding drifted")
	}
}

func TestSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := selectionTrustedCoverageStaticAnalysisBaselineBlockadeFixture()
	for name, mutate := range map[string]func(*coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade){
		"missing": func(value *coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade) {
			*value = coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade{}
		},
		"binding": func(value *coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade) {
			value.Blocked = false
			value.BindingSHA256 = dependencySBOMLicenseArtifactAttestationPrerequisiteIdentity(*value)
		},
		"authority": func(value *coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade) {
			value.CoverageBaselineBuildAuthorized = true
			value.BindingSHA256 = dependencySBOMLicenseArtifactAttestationPrerequisiteIdentity(*value)
		},
		"lineage": func(value *coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade) {
			value.WorkProductEvidenceIndexBlockadeBindingSHA256 = ""
			value.BindingSHA256 = dependencySBOMLicenseArtifactAttestationPrerequisiteIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade(
				SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeInputs{CoverageStaticAnalysisBaselineBlockade: candidate},
			); err == nil {
				t.Fatal("drifted coverage-static-analysis-baseline prerequisite admitted")
			}
		})
	}
}

func TestSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeInputs{
		CoverageStaticAnalysisBaselineBlockade: selectionTrustedCoverageStaticAnalysisBaselineBlockadeFixture(),
	}
	valid, err := BuildSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened dependency-SBOM-license-artifact-attestation blockade validated")
			}
		})
	}
}

func TestSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockadeInputs{
		CoverageStaticAnalysisBaselineBlockade: selectionTrustedCoverageStaticAnalysisBaselineBlockadeFixture(),
	}
	first, err := BuildSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedCoverageStaticAnalysisBaselineDependencySBOMLicenseArtifactAttestationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("dependency-SBOM-license-artifact-attestation blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 || inputType.Field(0).Type != reflect.TypeOf(coveragebaseline.SelectionTrustedBranchEvidenceRetentionPlanCoverageStaticAnalysisBaselineBlockade{}) {
		t.Fatal("dependency-attestation operational input surface was introduced")
	}
	var historicalVerify func(string, Contract, Inventory, SPDXDocument) error = Verify
	var historicalDecodeContract func([]byte) (Contract, error) = DecodeContract
	var historicalDecodeInventory func([]byte) (Inventory, error) = DecodeInventory
	var historicalDecodeSPDX func([]byte) (SPDXDocument, error) = DecodeSPDX
	var historicalDecodeReceipt func([]byte) (Receipt, error) = DecodeReceipt
	if historicalVerify == nil || historicalDecodeContract == nil || historicalDecodeInventory == nil || historicalDecodeSPDX == nil || historicalDecodeReceipt == nil {
		t.Fatal("historical releaseattestation API missing")
	}
}
