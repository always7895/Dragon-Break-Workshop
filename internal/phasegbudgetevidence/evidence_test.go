package phasegbudgetevidence

import (
	"bytes"
	"encoding/json"
	"errors"
	"math"
	"reflect"
	"strings"
	"testing"
)

func TestAdmitPassesOnlyCompleteDirectBoundEvidence(t *testing.T) {
	policy := testPolicy()
	data := mustDocumentJSON(t, testDocument(policy))

	first, err := Admit(data, policy)
	if err != nil {
		t.Fatalf("valid evidence rejected: %v", err)
	}
	second, err := Admit(data, policy)
	if err != nil {
		t.Fatalf("deterministic replay rejected: %v", err)
	}
	if first.Status != StatusPass || !first.Complete || len(first.Findings) != 0 || len(first.SceneResults) != MinimumRequiredSceneCount {
		t.Fatalf("complete direct evidence did not pass: %+v", first)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("admission decision is not deterministic")
	}
	if first.SceneResults[0].SceneID != "scene-city" || first.SceneResults[0].P95ObservedDrawCalls != 120 || first.SceneResults[0].ShaderCompileEventCount != 1 {
		t.Fatalf("unexpected deterministic scene result: %+v", first.SceneResults[0])
	}
	for _, scene := range first.SceneResults[1:] {
		if scene.ShaderCompileEventCount != 0 || scene.TotalShaderCompileMicroseconds != 0 {
			t.Fatalf("trace-complete zero shader activity was not represented honestly: %+v", scene)
		}
	}
}

func TestAdmitFailsClosedWhenEvidenceIsAbsent(t *testing.T) {
	got, err := Admit(nil, testPolicy())
	if !errors.Is(err, ErrEvidenceRequired) || got.Status != StatusEvidenceRequired || got.Complete {
		t.Fatalf("missing evidence did not fail closed: decision=%+v err=%v", got, err)
	}
}

func TestAdmitClassifiesIncompleteEvidenceWithoutManufacturingPass(t *testing.T) {
	cases := map[string]func(*Document){
		"capture_set":   func(document *Document) { document.CaptureComplete = false },
		"missing_scene": func(document *Document) { document.Scenes = document.Scenes[:3] },
		"scene_capture": func(document *Document) { document.Scenes[0].CaptureComplete = false },
		"draw_trace":    func(document *Document) { document.Scenes[0].DrawCallTraceComplete = false },
		"shader_trace":  func(document *Document) { document.Scenes[0].ShaderCompilationTraceComplete = false },
		"steady_frames": func(document *Document) { document.Scenes[0].Frames = document.Scenes[0].Frames[:2] },
		"cold_compile":  func(document *Document) { document.Scenes[0].ShaderCompilations = nil },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			policy := testPolicy()
			document := testDocument(policy)
			mutate(&document)
			got, err := Admit(mustDocumentJSON(t, document), policy)
			if err != nil || got.Status != StatusEvidenceRequired || got.Status == StatusPass || got.Complete {
				t.Fatalf("incomplete evidence misclassified: decision=%+v err=%v", got, err)
			}
		})
	}
}

func TestAdmitSeparatesBudgetAndRuntimeFailures(t *testing.T) {
	policy := testPolicy()
	budgetDocument := testDocument(policy)
	budgetDocument.Scenes[0].Frames[2].DrawCallCount = policy.MaxDrawCallsPerFrame + 1
	budgetDocument.Scenes[0].ShaderCompilations[0].DurationMicroseconds = policy.MaxShaderCompileEventMicroseconds + 1
	budget, err := Admit(mustDocumentJSON(t, budgetDocument), policy)
	if err != nil || budget.Status != StatusBudgetExceeded || !budget.Complete {
		t.Fatalf("complete over-budget evidence misclassified: decision=%+v err=%v", budget, err)
	}

	runtimeDocument := testDocument(policy)
	runtimeDocument.Scenes[2].RuntimeFaultCount = 1
	runtimeResult, err := Admit(mustDocumentJSON(t, runtimeDocument), policy)
	if err != nil || runtimeResult.Status != StatusRuntimeFail || !runtimeResult.Complete {
		t.Fatalf("runtime fault misclassified: decision=%+v err=%v", runtimeResult, err)
	}
}

func TestAdmitRejectsProxyWrongSourceAndIdentityDrift(t *testing.T) {
	cases := map[string]func(*Document){
		"draw_proxy":        func(document *Document) { document.Channels.DrawCallCount.Proxy = true },
		"draw_not_direct":   func(document *Document) { document.Channels.DrawCallCount.Direct = false },
		"draw_wrong_source": func(document *Document) { document.Channels.DrawCallCount.SourceClass = "FRAME_PRESENT_COUNTER" },
		"draw_wrong_method": func(document *Document) { document.Channels.DrawCallCount.Method = "FRAME_TIME_PROXY" },
		"shader_proxy":      func(document *Document) { document.Channels.ShaderCompilationTime.Proxy = true },
		"shader_not_direct": func(document *Document) { document.Channels.ShaderCompilationTime.Direct = false },
		"shader_wrong_source": func(document *Document) {
			document.Channels.ShaderCompilationTime.SourceClass = "CACHE_TIMESTAMP_PROXY"
		},
		"shader_wrong_method": func(document *Document) { document.Channels.ShaderCompilationTime.Method = "LOG_LINE_PROXY" },
		"renderer_drift":      func(document *Document) { document.Context.RendererIdentitySHA256 = hashByte('f') },
		"tool_drift":          func(document *Document) { document.Context.Instrument.ExecutableSHA256 = hashByte('e') },
		"scene_drift":         func(document *Document) { document.Scenes[0].SceneIdentitySHA256 = hashByte('d') },
		"unredacted":          func(document *Document) { document.PrivacyRedacted = false },
		"no_d3d11":            func(document *Document) { document.Context.Instrument.D3D11Supported = false },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			policy := testPolicy()
			document := testDocument(policy)
			mutate(&document)
			got, err := Admit(mustDocumentJSON(t, document), policy)
			if !errors.Is(err, ErrInvalidEvidence) || got.Status != StatusInvalidEvidence {
				t.Fatalf("untrusted evidence was admitted: decision=%+v err=%v", got, err)
			}
		})
	}
}

func TestDecodeStrictRejectsMalformedAndOversizedShapes(t *testing.T) {
	policy := testPolicy()
	valid := mustDocumentJSON(t, testDocument(policy))
	var top map[string]any
	if err := json.Unmarshal(valid, &top); err != nil {
		t.Fatal(err)
	}

	missing := cloneAnyMap(top)
	delete(missing, "capture_complete")
	unknown := cloneAnyMap(top)
	unknown["unreviewed_metric"] = true
	nestedUnknown := cloneAnyMap(top)
	context := cloneAnyMap(nestedUnknown["context"].(map[string]any))
	instrument := cloneAnyMap(context["instrument"].(map[string]any))
	instrument["local_path"] = `C:\private\tool.exe`
	context["instrument"] = instrument
	nestedUnknown["context"] = context
	nonBoolean := cloneAnyMap(top)
	nonBoolean["privacy_redacted"] = "true"
	duplicate := strings.TrimSuffix(string(valid), "}") + `,"scope":"DEVELOPMENT_ONLY_PHASE_G_BUDGET_INSTRUMENTATION_EVIDENCE"}`

	cases := map[string][]byte{
		"missing":        mustAnyJSON(t, missing),
		"unknown":        mustAnyJSON(t, unknown),
		"nested_unknown": mustAnyJSON(t, nestedUnknown),
		"non_boolean":    mustAnyJSON(t, nonBoolean),
		"duplicate":      []byte(duplicate),
		"trailing":       append(append([]byte(nil), valid...), []byte(` {}`)...),
		"non_object":     []byte(`[]`),
		"oversized":      bytes.Repeat([]byte{' '}, MaxEvidenceBytes+1),
	}
	for name, data := range cases {
		t.Run(name, func(t *testing.T) {
			if _, err := DecodeStrict(data); err == nil {
				t.Fatalf("%s input did not fail closed", name)
			}
		})
	}
}

func TestAdmitRejectsInvalidSamplesAndCardinality(t *testing.T) {
	cases := map[string]func(*Document){
		"zero_draw": func(document *Document) { document.Scenes[0].Frames[1].DrawCallCount = 0 },
		"nonmonotonic_frame": func(document *Document) {
			document.Scenes[0].Frames[2].FrameIndex = document.Scenes[0].Frames[1].FrameIndex
		},
		"zero_shader": func(document *Document) { document.Scenes[0].ShaderCompilations[0].DurationMicroseconds = 0 },
		"duplicate_shader": func(document *Document) {
			document.Scenes[0].ShaderCompilations = append(document.Scenes[0].ShaderCompilations, document.Scenes[0].ShaderCompilations[0])
		},
		"duplicate_scene":  func(document *Document) { document.Scenes[1] = document.Scenes[0] },
		"unreviewed_scene": func(document *Document) { document.Scenes[0].SceneID = "scene-unreviewed" },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			policy := testPolicy()
			document := testDocument(policy)
			mutate(&document)
			got, err := Admit(mustDocumentJSON(t, document), policy)
			if !errors.Is(err, ErrInvalidEvidence) || got.Status != StatusInvalidEvidence {
				t.Fatalf("invalid evidence was admitted: decision=%+v err=%v", got, err)
			}
		})
	}

	policy := testPolicy()
	overflow := testDocument(policy)
	overflow.Scenes[0].ShaderCompilations = []ShaderCompileMeasurement{
		{EventID: "compile-a", Stage: "PIXEL", Phase: "COLD_START", DurationMicroseconds: math.MaxUint64},
		{EventID: "compile-b", Stage: "VERTEX", Phase: "WARMUP", DurationMicroseconds: 1},
	}
	got, err := Admit(mustDocumentJSON(t, overflow), policy)
	if !errors.Is(err, ErrInvalidEvidence) || got.Status != StatusInvalidEvidence {
		t.Fatalf("overflowing evidence was admitted: decision=%+v err=%v", got, err)
	}
}

func TestAdmitRejectsInvalidPolicy(t *testing.T) {
	cases := map[string]func(*Policy){
		"too_few_scenes":  func(policy *Policy) { policy.RequiredScenes = policy.RequiredScenes[:3] },
		"duplicate_scene": func(policy *Policy) { policy.RequiredScenes[1] = policy.RequiredScenes[0] },
		"zero_threshold":  func(policy *Policy) { policy.MaxDrawCallsPerFrame = 0 },
		"frame_bound":     func(policy *Policy) { policy.MaxFramesPerScene = HardMaxFramesPerScene + 1 },
		"pathlike_tool":   func(policy *Policy) { policy.ExpectedContext.Instrument.ToolID = `C:\tool.exe` },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			policy := testPolicy()
			mutate(&policy)
			got, err := Admit(mustDocumentJSON(t, testDocument(testPolicy())), policy)
			if !errors.Is(err, ErrInvalidPolicy) || got.Status != StatusInvalidPolicy {
				t.Fatalf("invalid policy did not fail closed: decision=%+v err=%v", got, err)
			}
		})
	}
}

func TestExpectedVocabularyAndBoundsRemainClosed(t *testing.T) {
	got := []any{
		SchemaVersion, Scope, MaxEvidenceBytes, HardMaxScenes, HardMaxFramesPerScene, HardMaxShaderEventsPerScene,
		DrawCallMeasurementKind, DrawCallSourceClass, DrawCallUnit, DrawCallMethod,
		ShaderMeasurementKind, ShaderSourceClass, ShaderUnit, ShaderMethod,
	}
	want := []any{
		"modops.phase-g-budget-instrumentation-evidence.v1", "DEVELOPMENT_ONLY_PHASE_G_BUDGET_INSTRUMENTATION_EVIDENCE", 8 << 20, 64, 10000, 10000,
		"DRAW_CALL_COUNT", "DIRECT_GRAPHICS_API_EVENT_STREAM", "draw_calls", "DIRECT_GRAPHICS_API_CAPTURE",
		"SHADER_COMPILATION_DURATION", "DIRECT_SHADER_COMPILER_EVENT_STREAM", "microseconds", "NATIVE_SHADER_COMPILER_TRACE",
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("closed vocabulary or bounds drifted: got %v want %v", got, want)
	}
}

func testPolicy() Policy {
	context := Context{
		RendererIdentitySHA256:      hashByte('1'),
		ConfigurationIdentitySHA256: hashByte('2'),
		ProfileIdentitySHA256:       hashByte('3'),
		LoadOrderIdentitySHA256:     hashByte('4'),
		EvidenceIndexSHA256:         hashByte('5'),
		Instrument: InstrumentIdentity{
			ToolID:             "capture-tool",
			Version:            "1.0.0",
			DistributionSHA256: hashByte('6'),
			ExecutableSHA256:   hashByte('7'),
			D3D11Supported:     true,
		},
	}
	sceneIDs := []string{"scene-city", "scene-dungeon", "scene-interior", "scene-wilderness"}
	sceneHashBytes := []byte{'8', '9', 'a', 'b'}
	cameraHashBytes := []byte{'c', 'd', 'e', 'f'}
	required := make([]SceneRequirement, 0, len(sceneIDs))
	for index, sceneID := range sceneIDs {
		required = append(required, SceneRequirement{
			SceneID:              sceneID,
			SceneIdentitySHA256:  hashByte(sceneHashBytes[index]),
			CameraIdentitySHA256: hashByte(cameraHashBytes[index]),
		})
	}
	return Policy{
		ExpectedEvidenceSetID:              "phase-g-evidence-set",
		ExpectedContext:                    context,
		RequiredScenes:                     required,
		MinSteadyStateFramesPerScene:       3,
		MaxFramesPerScene:                  100,
		MaxShaderEventsPerScene:            100,
		MaxDrawCallsPerFrame:               500,
		MaxP95DrawCallsPerFrame:            500,
		MaxShaderCompileEventMicroseconds:  5000,
		MaxTotalShaderCompileMicroseconds:  10000,
		RequireColdStartShaderCompileEvent: true,
		RequireZeroRuntimeFaults:           true,
	}
}

func testDocument(policy Policy) Document {
	scenes := make([]SceneEvidence, 0, len(policy.RequiredScenes))
	for index, required := range policy.RequiredScenes {
		events := []ShaderCompileMeasurement{}
		if index == 0 {
			events = append(events, ShaderCompileMeasurement{EventID: "compile-cold", Stage: "PIXEL", Phase: "COLD_START", DurationMicroseconds: 1000})
		}
		scenes = append(scenes, SceneEvidence{
			SceneID:                        required.SceneID,
			SceneIdentitySHA256:            required.SceneIdentitySHA256,
			CameraIdentitySHA256:           required.CameraIdentitySHA256,
			CaptureComplete:                true,
			DrawCallTraceComplete:          true,
			ShaderCompilationTraceComplete: true,
			RuntimeFaultCount:              0,
			Frames: []FrameMeasurement{
				{FrameIndex: 1, Phase: "WARMUP", DrawCallCount: 90},
				{FrameIndex: 2, Phase: "STEADY_STATE", DrawCallCount: 100},
				{FrameIndex: 3, Phase: "STEADY_STATE", DrawCallCount: 110},
				{FrameIndex: 4, Phase: "STEADY_STATE", DrawCallCount: 120},
			},
			ShaderCompilations: events,
		})
	}
	return Document{
		SchemaVersion:   SchemaVersion,
		Scope:           Scope,
		EvidenceSetID:   policy.ExpectedEvidenceSetID,
		Context:         policy.ExpectedContext,
		CaptureComplete: true,
		PrivacyRedacted: true,
		Channels: Channels{
			DrawCallCount: MeasurementChannel{
				MeasurementKind: DrawCallMeasurementKind,
				SourceClass:     DrawCallSourceClass,
				Unit:            DrawCallUnit,
				Method:          DrawCallMethod,
				Direct:          true,
				Proxy:           false,
			},
			ShaderCompilationTime: MeasurementChannel{
				MeasurementKind: ShaderMeasurementKind,
				SourceClass:     ShaderSourceClass,
				Unit:            ShaderUnit,
				Method:          ShaderMethod,
				Direct:          true,
				Proxy:           false,
			},
		},
		Scenes: scenes,
	}
}

func hashByte(value byte) string {
	return strings.Repeat(string([]byte{value}), 64)
}

func mustDocumentJSON(t *testing.T, document Document) []byte {
	t.Helper()
	return mustAnyJSON(t, document)
}

func mustAnyJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func cloneAnyMap(input map[string]any) map[string]any {
	output := make(map[string]any, len(input))
	for key, value := range input {
		output[key] = value
	}
	return output
}
