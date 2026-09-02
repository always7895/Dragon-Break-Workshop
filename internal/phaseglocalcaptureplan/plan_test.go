package phaseglocalcaptureplan

import (
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/effectiveauthority"
	"skyrimmodops/supervisor/internal/phaseginstrumentation"
)

func TestDecodeAndBuildReadyPlanIsDeterministicAndNonExecuting(t *testing.T) {
	data := mustRequestJSON(t, validRequest())
	request, err := DecodeStrict(data)
	if err != nil {
		t.Fatalf("valid request rejected: %v", err)
	}
	first, err := Build(request)
	if err != nil {
		t.Fatalf("valid request could not be planned: %v", err)
	}
	second, err := Build(request)
	if err != nil {
		t.Fatalf("second planning pass failed: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("collection planning is not deterministic")
	}
	if first.Status != StatusReadyForSeparateAuthorization || !first.ReadyForSeparateAuthorization {
		t.Fatalf("qualified request did not reach the separate-authorization boundary: %+v", first)
	}
	if first.DirectActionAuthorized || first.ActionPerformed || first.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" {
		t.Fatalf("static planning widened authority or performed action: %+v", first)
	}
	if first.MeasurementBoundary != phaseginstrumentation.MeasurementBoundary() {
		t.Fatal("result measurement boundary drifted")
	}
	wantScenes := []string{"scene-city-reviewed-001", "scene-dungeon-reviewed-001", "scene-interior-reviewed-001", "scene-wilderness-reviewed-001"}
	if !reflect.DeepEqual(first.SceneIDs, wantScenes) {
		t.Fatalf("scene ordering is not deterministic: %v", first.SceneIDs)
	}
}

func TestBuildBlocksWhenExactToolIsNotQualified(t *testing.T) {
	request := validRequest()
	request.Tool = phaseginstrumentation.ToolCapability{}
	result, err := Build(request)
	if err != nil {
		t.Fatalf("honest absent-tool state should be a blocked plan, not malformed input: %v", err)
	}
	if result.Status != StatusBlockedNoQualifiedTool || result.ReadyForSeparateAuthorization || result.DirectActionAuthorized || result.ActionPerformed {
		t.Fatalf("absent tool did not remain fail closed: %+v", result)
	}
	if !reflect.DeepEqual(result.Findings, []string{"TOOL_NOT_INSTALLED"}) {
		t.Fatalf("absent-tool finding drifted: %v", result.Findings)
	}
}

func TestBuildBlocksIncompleteNonProxyCapability(t *testing.T) {
	request := validRequest()
	request.Tool.ShaderCompileDurationEvidence = "CACHE_TIMESTAMP_PROXY"
	result, err := Build(request)
	if err != nil {
		t.Fatalf("bounded incomplete capability should return a blocked assessment: %v", err)
	}
	if result.Status != StatusBlockedNoQualifiedTool || result.ReadyForSeparateAuthorization {
		t.Fatalf("incomplete capability did not remain blocked: %+v", result)
	}
	if !reflect.DeepEqual(result.Findings, []string{"SHADER_COMPILE_DURATION_NON_PROXY"}) {
		t.Fatalf("incomplete capability finding drifted: %v", result.Findings)
	}
}

func TestValidateRejectsAuthorityWideningAndDirectAction(t *testing.T) {
	cases := map[string]func(*Request){
		"active_policy_open": func(request *Request) {
			request.ActivePolicy.RuntimeCaptureAuthorized = true
		},
		"measurement_boundary_missing": func(request *Request) {
			request.ProposedMeasurementBoundary.RuntimeInputAuthorized = false
		},
		"measurement_boundary_widened": func(request *Request) {
			request.ProposedMeasurementBoundary.ModActivationAuthorized = true
		},
		"activation_requested": func(request *Request) {
			request.ActivationRequested = true
		},
		"direct_action_requested": func(request *Request) {
			request.DirectActionRequested = true
		},
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			request := validRequest()
			mutate(&request)
			if err := Validate(request); err == nil {
				t.Fatalf("%s did not fail closed", name)
			}
		})
	}
}

func TestValidateRejectsIncompletePrivacyPreflightRollbackAndOutput(t *testing.T) {
	cases := map[string]func(*Request){
		"network_transfer": func(request *Request) {
			request.Output.NetworkTransferAuthorized = true
		},
		"missing_byte_binding": func(request *Request) {
			request.Output.ByteBindingRequired = false
		},
		"missing_redaction": func(request *Request) {
			request.Privacy.RedactionRequired = false
		},
		"background_invocation": func(request *Request) {
			request.HumanPreflight.NoBackgroundAutomaticInvocation = false
		},
		"missing_final_hash": func(request *Request) {
			request.Rollback.FinalConfigurationHashMatchRequired = false
		},
		"missing_save_proof": func(request *Request) {
			request.Rollback.SaveStateUnchangedRequired = false
		},
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			request := validRequest()
			mutate(&request)
			if err := Validate(request); err == nil {
				t.Fatalf("%s did not fail closed", name)
			}
		})
	}
}

func TestValidateRejectsBadSceneMatrixAndPrivacySensitiveTokens(t *testing.T) {
	cases := map[string]func(*Request){
		"too_few_scenes": func(request *Request) {
			request.SceneIDs = request.SceneIDs[:3]
		},
		"duplicate_scene": func(request *Request) {
			request.SceneIDs[3] = request.SceneIDs[0]
		},
		"pathlike_plan": func(request *Request) {
			request.PlanID = `C:\private\capture`
		},
		"accountlike_destination": func(request *Request) {
			request.Output.DestinationID = "users-private-capture-001"
		},
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			request := validRequest()
			mutate(&request)
			if err := Validate(request); err == nil {
				t.Fatalf("%s did not fail closed", name)
			}
		})
	}
}

func TestDecodeStrictRejectsMissingUnknownDuplicateNonBooleanAndTrailingData(t *testing.T) {
	valid := mustRequestJSON(t, validRequest())
	var root map[string]any
	if err := json.Unmarshal(valid, &root); err != nil {
		t.Fatal(err)
	}

	missing := cloneMap(root)
	delete(missing, "human_preflight")

	unknown := cloneMap(root)
	unknown["unreviewed_action"] = true

	missingNested := cloneMap(root)
	privacy := cloneMap(missingNested["privacy"].(map[string]any))
	delete(privacy, "absolute_paths_prohibited")
	missingNested["privacy"] = privacy

	nonBoolean := cloneMap(root)
	output := cloneMap(nonBoolean["output"].(map[string]any))
	output["private_evidence_only"] = "true"
	nonBoolean["output"] = output

	duplicate := []byte(strings.Replace(string(valid), `"redaction_required":true`, `"redaction_required":true,"redaction_required":true`, 1))
	trailing := append(append([]byte(nil), valid...), []byte(` {}`)...)

	cases := map[string][]byte{
		"missing":        mustAnyJSON(t, missing),
		"unknown":        mustAnyJSON(t, unknown),
		"missing_nested": mustAnyJSON(t, missingNested),
		"non_boolean":    mustAnyJSON(t, nonBoolean),
		"duplicate":      duplicate,
		"trailing":       trailing,
		"non_object":     []byte(`[]`),
	}
	for name, data := range cases {
		t.Run(name, func(t *testing.T) {
			if _, err := DecodeStrict(data); err == nil {
				t.Fatalf("%s input did not fail closed", name)
			}
		})
	}
}

func TestDecodeStrictRejectsMissingAuthorityField(t *testing.T) {
	valid := mustRequestJSON(t, validRequest())
	var root map[string]any
	if err := json.Unmarshal(valid, &root); err != nil {
		t.Fatal(err)
	}
	active := cloneMap(root["active_policy"].(map[string]any))
	delete(active, "runtime_capture_authorized")
	root["active_policy"] = active
	if _, err := DecodeStrict(mustAnyJSON(t, root)); err == nil {
		t.Fatal("missing active-policy field did not fail closed")
	}
}

func TestBuildReturnsInvalidResultForInvalidRequest(t *testing.T) {
	request := validRequest()
	request.ActivationRequested = true
	result, err := Build(request)
	if err == nil || result.Status != StatusInvalidRequest || len(result.Findings) != 1 {
		t.Fatalf("invalid request was not classified deterministically: result=%+v err=%v", result, err)
	}
}

func validRequest() Request {
	return Request{
		SchemaVersion: SchemaVersion,
		Scope:         Scope,
		PlanID:        "phase-g-plan-001",
		EvidenceSetID: "phase-g-evidence-set-001",
		Tool: phaseginstrumentation.ToolCapability{
			Installed:                      true,
			ToolID:                         "graphics-capture-tool-001",
			Version:                        "1.0.0",
			ExecutableSHA256:               strings.Repeat("A", 64),
			DistributionSHA256:             strings.Repeat("B", 64),
			ProvenanceSHA256:               strings.Repeat("C", 64),
			TargetAPI:                      phaseginstrumentation.TargetGraphicsAPI,
			DrawCallCountEvidence:          phaseginstrumentation.DrawCallEvidenceNonProxy,
			ShaderCompileDurationEvidence:  phaseginstrumentation.ShaderTimeEvidenceNonProxy,
			OutputByteBindingSupported:     true,
			PrivacyScrubSupported:          true,
			NoPersistentSystemMutation:     true,
			NoConfigOrDriverMutation:       true,
			NoShaderOrPostprocessInjection: true,
		},
		SceneIDs: []string{
			"scene-wilderness-reviewed-001",
			"scene-city-reviewed-001",
			"scene-interior-reviewed-001",
			"scene-dungeon-reviewed-001",
		},
		Output: OutputPlan{
			DestinationID:             "private-evidence-destination-001",
			ByteBindingRequired:       true,
			ManifestRequired:          true,
			PrivateEvidenceOnly:       true,
			NetworkTransferAuthorized: false,
		},
		Privacy: PrivacyPlan{
			RedactionRequired:                     true,
			AbsolutePathsProhibited:               true,
			OSAccountNamesProhibited:              true,
			DevelopmentIdentityProhibited:         true,
			InstallationIdentifiersProhibited:     true,
			WorkflowIdentifiersProhibited:         true,
			SecretsAndEnvironmentValuesProhibited: true,
		},
		HumanPreflight: HumanPreflight{
			VisibleSummaryRequired:           true,
			ExplicitInteractiveStartRequired: true,
			NoBackgroundAutomaticInvocation:  true,
			AbortBeforeMutationOnMismatch:    true,
		},
		Rollback: RollbackPlan{
			DisposableWorkspaceRequired:         true,
			OriginalConfigurationHashRequired:   true,
			FinalConfigurationHashMatchRequired: true,
			DriverStateUnchangedRequired:        true,
			ShaderStateUnchangedRequired:        true,
			SaveStateUnchangedRequired:          true,
			NoPersistentServiceRequired:         true,
		},
		ActivePolicy:                effectiveauthority.Boundary{},
		ProposedMeasurementBoundary: phaseginstrumentation.MeasurementBoundary(),
		ActivationRequested:         false,
		DirectActionRequested:       false,
	}
}

func mustRequestJSON(t *testing.T, request Request) []byte {
	t.Helper()
	return mustAnyJSON(t, request)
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
