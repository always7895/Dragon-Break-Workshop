package materializationverify

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/executionpreflight"
	"skyrimmodops/supervisor/internal/materializeexec"
)

func materializationVerificationExecutionPreflightFixture() executionpreflight.SelectionTrustedExecutionPreflightBlockade {
	hash := strings.Repeat("A", 64)
	result := executionpreflight.SelectionTrustedExecutionPreflightBlockade{
		SchemaVersion: executionpreflight.SelectionTrustedExecutionPreflightBlockadeSchemaVersion,
		DestinationAdmissionBlockadeBindingSHA256: hash,
		MaterializationPlanBlockadeBindingSHA256:  hash,
		LayoutPreflightBlockadeBindingSHA256:      hash,
		LayoutResolutionBlockadeBindingSHA256:     hash,
		StaticLayoutBlockadeBindingSHA256:         hash,
		PayloadAdmissionBlockadeBindingSHA256:     hash,
		StagedContentInventoryBindingSHA256:       hash,
		StagingVerificationBindingSHA256:          hash,
		QuarantineExtractionBindingSHA256:         hash,
		QuarantineVerificationBindingSHA256:       hash,
		DownloadExecutionBlockadeBindingSHA256:    hash,
		SelectionTrustedPlanBindingSHA256:         hash,
		AdaptiveTrustedPlanBindingSHA256:          hash,
		SelectionTrustedManifestBindingSHA256:     hash,
		AdaptiveManifestBindingSHA256:             hash,
		FileSelectionEvidenceTrustBindingSHA256:   hash,
		AcquisitionManifestDocumentSHA256:         hash,
		LinkResolutionTrustBindingSHA256:          hash,
		LinkResolutionDocumentSHA256:              hash,
		DownloadPlanDocumentSHA256:                hash,
		DownloadPlanSHA256:                        hash,
		ManifestEvaluationUnix:                    1_800_000_000,
		LinkResolutionEvaluationUnix:              1_800_000_001,
		DevelopmentOnly:                           true,
		PlanningOnly:                              true,
		ReadOnly:                                  true,
		Blocked:                                   true,
		BlockReason:                               executionpreflight.SelectionTrustedExecutionPreflightBlockadeReason,
	}
	result.BindingSHA256 = materializationVerificationExecutionPreflightIdentity(result)
	return result
}

func materializationVerificationExecutionBlockadeFixture(t *testing.T) materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockade {
	t.Helper()
	result, err := materializeexec.BuildSelectionTrustedExecutionPreflightMaterializationExecutionBlockade(
		materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockadeInputs{
			ExecutionPreflightBlockade: materializationVerificationExecutionPreflightFixture(),
		},
	)
	if err != nil {
		t.Fatal(err)
	}
	return result
}

func TestSelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeRequiresClosedExecutionAndDeniesAuthority(t *testing.T) {
	upstream := materializationVerificationExecutionBlockadeFixture(t)
	inputs := SelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeInputs{MaterializationExecutionBlockade: upstream}
	result, err := BuildSelectionTrustedMaterializationExecutionMaterializationVerificationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedMaterializationExecutionMaterializationVerificationBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.MaterializationExecutionBlockadeBindingSHA256 != upstream.BindingSHA256 ||
		result.ExecutionPreflightBlockadeBindingSHA256 != upstream.ExecutionPreflightBlockadeBindingSHA256 ||
		result.DestinationAdmissionBlockadeBindingSHA256 != upstream.DestinationAdmissionBlockadeBindingSHA256 ||
		result.MaterializationPlanBlockadeBindingSHA256 != upstream.MaterializationPlanBlockadeBindingSHA256 ||
		result.LayoutPreflightBlockadeBindingSHA256 != upstream.LayoutPreflightBlockadeBindingSHA256 ||
		result.StagingVerificationBindingSHA256 != upstream.StagingVerificationBindingSHA256 ||
		result.DownloadPlanDocumentSHA256 != upstream.DownloadPlanDocumentSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix {
		t.Fatal("upstream selection-trusted materialization-execution lineage was not preserved")
	}
	if result.SchemaVersion != SelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		selectionTrustedMaterializationExecutionMaterializationVerificationAuthorityOpen(result) {
		t.Fatal("materialization-verification blockade widened authority")
	}
	if result.BindingSHA256 != selectionTrustedMaterializationExecutionMaterializationVerificationBlockadeIdentity(result) {
		t.Fatal("materialization-verification blockade binding drifted")
	}
}

func TestSelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := materializationVerificationExecutionBlockadeFixture(t)
	for name, mutate := range map[string]func(*materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockade){
		"missing": func(value *materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockade) {
			*value = materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockade{}
		},
		"binding": func(value *materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockade) {
			value.Blocked = false
			value.BindingSHA256 = materializationExecutionBlockadeTestIdentity(*value)
		},
		"authority": func(value *materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockade) {
			value.MaterializationExecutionAuthorized = true
			value.BindingSHA256 = materializationExecutionBlockadeTestIdentity(*value)
		},
		"lineage": func(value *materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockade) {
			value.ExecutionPreflightBlockadeBindingSHA256 = ""
			value.BindingSHA256 = materializationExecutionBlockadeTestIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedMaterializationExecutionMaterializationVerificationBlockade(SelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeInputs{MaterializationExecutionBlockade: candidate}); err == nil {
				t.Fatal("drifted materialization-execution blockade admitted")
			}
		})
	}
}

func TestSelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeInputs{MaterializationExecutionBlockade: materializationVerificationExecutionBlockadeFixture(t)}
	valid, err := BuildSelectionTrustedMaterializationExecutionMaterializationVerificationBlockade(inputs)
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
			candidate.BindingSHA256 = selectionTrustedMaterializationExecutionMaterializationVerificationBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedMaterializationExecutionMaterializationVerificationBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened materialization-verification blockade validated")
			}
		})
	}
}

func TestSelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeIsDeterministicAndDoesNotReplaceHistoricalVerify(t *testing.T) {
	inputs := SelectionTrustedMaterializationExecutionMaterializationVerificationBlockadeInputs{MaterializationExecutionBlockade: materializationVerificationExecutionBlockadeFixture(t)}
	first, err := BuildSelectionTrustedMaterializationExecutionMaterializationVerificationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedMaterializationExecutionMaterializationVerificationBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("materialization-verification blockade is nondeterministic")
	}
	var historicalVerify func([]byte, []byte, []byte, Options) (Seal, error) = Verify
	if historicalVerify == nil {
		t.Fatal("historical materializationverify Verify API missing")
	}
}

func materializationVerificationExecutionPreflightIdentity(result executionpreflight.SelectionTrustedExecutionPreflightBlockade) string {
	result.BindingSHA256 = ""
	return materializationVerificationJSONIdentity(result)
}

func materializationExecutionBlockadeTestIdentity(result materializeexec.SelectionTrustedExecutionPreflightMaterializationExecutionBlockade) string {
	result.BindingSHA256 = ""
	return materializationVerificationJSONIdentity(result)
}

func materializationVerificationJSONIdentity(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
