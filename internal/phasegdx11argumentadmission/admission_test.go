package phasegdx11argumentadmission

import (
	"encoding/json"
	"reflect"
	"strings"
	"testing"
)

func TestAdmitBytesPreservesInconclusiveParserBehavior(t *testing.T) {
	data := mustEvidenceJSON(t, validEvidence())
	first, err := AdmitBytes(data)
	if err != nil {
		t.Fatalf("valid inconclusive evidence rejected: %v", err)
	}
	second, err := AdmitBytes(data)
	if err != nil {
		t.Fatalf("second deterministic admission failed: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("admission is not deterministic")
	}
	if first.Status != DecisionStatus ||
		!first.IdentityContinuity ||
		!first.BothCommandsReturnedNonzero ||
		!first.OutputsIdentical ||
		!first.NoFilesystemDelta ||
		!first.WorkspaceRemoved ||
		first.ParserDiscriminationProven ||
		first.DX11ArgumentAcceptanceProven ||
		first.D3D11CapabilityQualified ||
		!first.ReadyForSyntheticCapabilityProofPlan ||
		first.ReadyForSyntheticTraceExecution ||
		first.ReadyForRuntimeMeasurementAuthorization ||
		first.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		first.RuntimeActionAuthorized ||
		first.ActionPerformed ||
		first.NextRequiredEvidence != NextDevelopmentCheckpoint {
		t.Fatalf("admission decision drifted: %+v", first)
	}
}

func TestDecodeStrictRejectsMalformedMissingDuplicateUnknownAndPrivacyInput(t *testing.T) {
	valid := mustEvidenceJSON(t, validEvidence())
	var root map[string]any
	if err := json.Unmarshal(valid, &root); err != nil {
		t.Fatal(err)
	}

	missing := cloneMap(root)
	delete(missing, "workspace_removed")

	unknown := cloneMap(root)
	unknown["unreviewed"] = true

	nestedUnknown := cloneMap(root)
	positive := cloneMap(nestedUnknown["positive_result"].(map[string]any))
	positive["raw_output"] = "not allowed"
	nestedUnknown["positive_result"] = positive

	duplicate := strings.TrimSuffix(string(valid), "}") + `,"status":"INCONCLUSIVE_PARSER_BEHAVIOR"}`
	pathlike := cloneMap(root)
	pathlike["delivery_id"] = `C:\private\probe`

	cases := map[string][]byte{
		"empty":          nil,
		"missing":        mustAnyJSON(t, missing),
		"unknown":        mustAnyJSON(t, unknown),
		"nested_unknown": mustAnyJSON(t, nestedUnknown),
		"duplicate":      []byte(duplicate),
		"pathlike":       mustAnyJSON(t, pathlike),
		"trailing":       append(append([]byte(nil), valid...), []byte(` {}`)...),
	}
	for name, data := range cases {
		t.Run(name, func(t *testing.T) {
			if _, err := DecodeStrict(data); err == nil {
				t.Fatalf("%s input did not fail closed", name)
			}
		})
	}
}

func TestValidateRejectsPromotionAndIsolationDrift(t *testing.T) {
	tests := map[string]func(*Evidence){
		"positive accepted": func(e *Evidence) {
			e.PositiveResult.ExitCode = 0
		},
		"different output": func(e *Evidence) {
			e.OutputHashesDiffer = true
			e.NegativeControlResult.OutputSHA256 = strings.Repeat("B", 64)
		},
		"trace claimed": func(e *Evidence) {
			e.TraceCaptured = true
		},
		"capability claimed": func(e *Evidence) {
			e.D3D11CapabilityQualified = true
		},
		"filesystem delta": func(e *Evidence) {
			e.NoFilesystemDelta = false
		},
		"workspace retained": func(e *Evidence) {
			e.WorkspaceRemoved = false
		},
		"identity lost": func(e *Evidence) {
			e.IdentityContinuity = false
		},
		"nonempty manifest": func(e *Evidence) {
			e.AfterWorkspaceManifest.FileCount = 1
		},
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			evidence := validEvidence()
			mutate(&evidence)
			if err := Validate(evidence); err == nil {
				t.Fatal("tampered evidence did not fail closed")
			}
		})
	}
}

func validEvidence() Evidence {
	hash := strings.Repeat("A", 64)
	emptyHash := "E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855"
	return Evidence{
		SchemaVersion:            EvidenceSchemaVersion,
		DeliveryID:               DeliveryID,
		ProbeImplementation:      ProbeImplementation,
		ToolClass:                ToolClass,
		PositiveArguments:        append([]string(nil), positiveArguments...),
		NegativeControlArguments: append([]string(nil), controlArguments...),
		Status:                   EvidenceStatus,
		ProbeStage:               EvidenceStage,
		IdentityContinuity:       true,
		PositiveResult: CommandResult{
			ExitCode:             1,
			DurationMilliseconds: 187,
			OutputBytes:          1177,
			OutputLines:          19,
			OutputSHA256:         hash,
		},
		NegativeControlResult: CommandResult{
			ExitCode:             1,
			DurationMilliseconds: 154,
			OutputBytes:          1177,
			OutputLines:          19,
			OutputSHA256:         hash,
		},
		BeforeWorkspaceManifest: WorkspaceManifest{
			SHA256: emptyHash,
		},
		AfterWorkspaceManifest: WorkspaceManifest{
			SHA256: emptyHash,
		},
		NoFilesystemDelta:    true,
		WorkspaceRemoved:     true,
		NextRequiredEvidence: NextEvidence,
	}
}

func mustEvidenceJSON(t *testing.T, evidence Evidence) []byte {
	t.Helper()
	return mustAnyJSON(t, evidence)
}

func mustAnyJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func cloneMap(input map[string]any) map[string]any {
	output := make(map[string]any, len(input))
	for key, value := range input {
		output[key] = value
	}
	return output
}
