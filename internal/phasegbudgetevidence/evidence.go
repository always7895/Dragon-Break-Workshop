package phasegbudgetevidence

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"regexp"
	"sort"
	"strings"
)

const (
	SchemaVersion = "modops.phase-g-budget-instrumentation-evidence.v1"
	Scope         = "DEVELOPMENT_ONLY_PHASE_G_BUDGET_INSTRUMENTATION_EVIDENCE"

	MaxEvidenceBytes              = 8 << 20
	HardMaxScenes                 = 64
	HardMaxFramesPerScene         = 10000
	HardMaxShaderEventsPerScene   = 10000
	MinimumRequiredSceneCount     = 4
	MaximumOpaqueIdentifierLength = 128

	DrawCallMeasurementKind = "DRAW_CALL_COUNT"
	DrawCallSourceClass     = "DIRECT_GRAPHICS_API_EVENT_STREAM"
	DrawCallUnit            = "draw_calls"
	DrawCallMethod          = "DIRECT_GRAPHICS_API_CAPTURE"

	ShaderMeasurementKind = "SHADER_COMPILATION_DURATION"
	ShaderSourceClass     = "DIRECT_SHADER_COMPILER_EVENT_STREAM"
	ShaderUnit            = "microseconds"
	ShaderMethod          = "NATIVE_SHADER_COMPILER_TRACE"

	StatusPass             = "PASS"
	StatusBudgetExceeded   = "BUDGET_EXCEEDED"
	StatusRuntimeFail      = "RUNTIME_FAIL"
	StatusEvidenceRequired = "EVIDENCE_REQUIRED"
	StatusInvalidEvidence  = "INVALID_EVIDENCE"
	StatusInvalidPolicy    = "INVALID_POLICY"
)

var (
	ErrEvidenceRequired = errors.New("phase G budget instrumentation evidence is required")
	ErrInvalidEvidence  = errors.New("phase G budget instrumentation evidence is invalid")
	ErrInvalidPolicy    = errors.New("phase G budget instrumentation policy is invalid")

	opaqueTokenPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$`)
	framePhases        = map[string]struct{}{"WARMUP": {}, "STEADY_STATE": {}}
	shaderPhases       = map[string]struct{}{"COLD_START": {}, "WARMUP": {}, "STEADY_STATE": {}}
	shaderStages       = map[string]struct{}{
		"VERTEX": {}, "PIXEL": {}, "GEOMETRY": {}, "HULL": {}, "DOMAIN": {}, "COMPUTE": {}, "LIBRARY": {},
	}
)

// Context binds every measurement to exact renderer, configuration, profile,
// load-order, private evidence-index, and capture-tool identities. It contains
// no local path or account field.
type Context struct {
	RendererIdentitySHA256      string             `json:"renderer_identity_sha256"`
	ConfigurationIdentitySHA256 string             `json:"configuration_identity_sha256"`
	ProfileIdentitySHA256       string             `json:"profile_identity_sha256"`
	LoadOrderIdentitySHA256     string             `json:"load_order_identity_sha256"`
	EvidenceIndexSHA256         string             `json:"evidence_index_sha256"`
	Instrument                  InstrumentIdentity `json:"instrument"`
}

// InstrumentIdentity binds the reviewed capture tool without authorizing its
// installation or execution.
type InstrumentIdentity struct {
	ToolID             string `json:"tool_id"`
	Version            string `json:"version"`
	DistributionSHA256 string `json:"distribution_sha256"`
	ExecutableSHA256   string `json:"executable_sha256"`
	D3D11Supported     bool   `json:"d3d11_supported"`
}

// MeasurementChannel declares the only direct, non-proxy source vocabularies
// admitted by this package.
type MeasurementChannel struct {
	MeasurementKind string `json:"measurement_kind"`
	SourceClass     string `json:"source_class"`
	Unit            string `json:"unit"`
	Method          string `json:"method"`
	Direct          bool   `json:"direct"`
	Proxy           bool   `json:"proxy"`
}

type Channels struct {
	DrawCallCount         MeasurementChannel `json:"draw_call_count"`
	ShaderCompilationTime MeasurementChannel `json:"shader_compilation_time"`
}

// Document is a closed, bounded evidence envelope. Unknown, missing, duplicate,
// oversized, path-like, or identity-unbound input fails closed.
type Document struct {
	SchemaVersion   string          `json:"schema_version"`
	Scope           string          `json:"scope"`
	EvidenceSetID   string          `json:"evidence_set_id"`
	Context         Context         `json:"context"`
	Channels        Channels        `json:"channels"`
	CaptureComplete bool            `json:"capture_complete"`
	PrivacyRedacted bool            `json:"privacy_redacted"`
	Scenes          []SceneEvidence `json:"scenes"`
}

type SceneEvidence struct {
	SceneID                        string                     `json:"scene_id"`
	SceneIdentitySHA256            string                     `json:"scene_identity_sha256"`
	CameraIdentitySHA256           string                     `json:"camera_identity_sha256"`
	CaptureComplete                bool                       `json:"capture_complete"`
	DrawCallTraceComplete          bool                       `json:"draw_call_trace_complete"`
	ShaderCompilationTraceComplete bool                       `json:"shader_compilation_trace_complete"`
	RuntimeFaultCount              uint64                     `json:"runtime_fault_count"`
	Frames                         []FrameMeasurement         `json:"frames"`
	ShaderCompilations             []ShaderCompileMeasurement `json:"shader_compilations"`
}

type FrameMeasurement struct {
	FrameIndex    uint64 `json:"frame_index"`
	Phase         string `json:"phase"`
	DrawCallCount uint64 `json:"draw_call_count"`
}

type ShaderCompileMeasurement struct {
	EventID              string `json:"event_id"`
	Stage                string `json:"stage"`
	Phase                string `json:"phase"`
	DurationMicroseconds uint64 `json:"duration_microseconds"`
}

type SceneRequirement struct {
	SceneID              string
	SceneIdentitySHA256  string
	CameraIdentitySHA256 string
}

// Policy is separately reviewed and carries no runtime authority. It binds the
// exact expected context and defines bounded evidence and budget thresholds.
type Policy struct {
	ExpectedEvidenceSetID              string
	ExpectedContext                    Context
	RequiredScenes                     []SceneRequirement
	MinSteadyStateFramesPerScene       int
	MaxFramesPerScene                  int
	MaxShaderEventsPerScene            int
	MaxDrawCallsPerFrame               uint64
	MaxP95DrawCallsPerFrame            uint64
	MaxShaderCompileEventMicroseconds  uint64
	MaxTotalShaderCompileMicroseconds  uint64
	RequireColdStartShaderCompileEvent bool
	RequireZeroRuntimeFaults           bool
}

type Decision struct {
	Status        string        `json:"status"`
	Complete      bool          `json:"complete"`
	EvidenceSetID string        `json:"evidence_set_id,omitempty"`
	SceneResults  []SceneResult `json:"scene_results"`
	Findings      []string      `json:"findings"`
}

type SceneResult struct {
	SceneID                          string `json:"scene_id"`
	SteadyStateFrameCount            int    `json:"steady_state_frame_count"`
	MaximumObservedDrawCalls         uint64 `json:"maximum_observed_draw_calls"`
	P95ObservedDrawCalls             uint64 `json:"p95_observed_draw_calls"`
	ShaderCompileEventCount          int    `json:"shader_compile_event_count"`
	MaximumShaderCompileMicroseconds uint64 `json:"maximum_shader_compile_microseconds"`
	TotalShaderCompileMicroseconds   uint64 `json:"total_shader_compile_microseconds"`
}

var topLevelKeys = []string{
	"schema_version", "scope", "evidence_set_id", "context", "channels", "capture_complete", "privacy_redacted", "scenes",
}
var contextKeys = []string{
	"renderer_identity_sha256", "configuration_identity_sha256", "profile_identity_sha256", "load_order_identity_sha256", "evidence_index_sha256", "instrument",
}
var instrumentKeys = []string{
	"tool_id", "version", "distribution_sha256", "executable_sha256", "d3d11_supported",
}
var channelsKeys = []string{"draw_call_count", "shader_compilation_time"}
var channelKeys = []string{"measurement_kind", "source_class", "unit", "method", "direct", "proxy"}
var sceneKeys = []string{
	"scene_id", "scene_identity_sha256", "camera_identity_sha256", "capture_complete", "draw_call_trace_complete", "shader_compilation_trace_complete", "runtime_fault_count", "frames", "shader_compilations",
}
var frameKeys = []string{"frame_index", "phase", "draw_call_count"}
var shaderEventKeys = []string{"event_id", "stage", "phase", "duration_microseconds"}

// DecodeStrict parses exactly one bounded JSON object and rejects duplicate,
// unknown, missing, non-typed, or trailing input before semantic admission.
func DecodeStrict(data []byte) (Document, error) {
	if len(bytes.TrimSpace(data)) == 0 {
		return Document{}, ErrEvidenceRequired
	}
	if len(data) > MaxEvidenceBytes {
		return Document{}, fmt.Errorf("%w: envelope exceeds %d bytes", ErrInvalidEvidence, MaxEvidenceBytes)
	}
	if err := rejectDuplicateKeys(data); err != nil {
		return Document{}, fmt.Errorf("%w: %v", ErrInvalidEvidence, err)
	}
	if err := validateShape(data); err != nil {
		return Document{}, fmt.Errorf("%w: %v", ErrInvalidEvidence, err)
	}

	var out Document
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&out); err != nil {
		return Document{}, fmt.Errorf("%w: decode typed evidence: %v", ErrInvalidEvidence, err)
	}
	var trailing json.RawMessage
	if err := dec.Decode(&trailing); !errors.Is(err, io.EOF) {
		if err == nil {
			return Document{}, fmt.Errorf("%w: trailing JSON value", ErrInvalidEvidence)
		}
		return Document{}, fmt.Errorf("%w: trailing JSON: %v", ErrInvalidEvidence, err)
	}
	return out, nil
}

// Admit validates and deterministically evaluates already-captured evidence. It
// performs no filesystem, process, graphics, game, or network I/O.
func Admit(data []byte, policy Policy) (Decision, error) {
	if err := validatePolicy(policy); err != nil {
		return Decision{Status: StatusInvalidPolicy, SceneResults: []SceneResult{}, Findings: []string{"INVALID_POLICY"}}, err
	}
	if len(bytes.TrimSpace(data)) == 0 {
		return Decision{Status: StatusEvidenceRequired, SceneResults: []SceneResult{}, Findings: []string{"EVIDENCE_ABSENT"}}, ErrEvidenceRequired
	}

	document, err := DecodeStrict(data)
	if err != nil {
		status := StatusInvalidEvidence
		if errors.Is(err, ErrEvidenceRequired) {
			status = StatusEvidenceRequired
		}
		return Decision{Status: status, SceneResults: []SceneResult{}, Findings: []string{status}}, err
	}
	if err := validateDocument(document, policy); err != nil {
		return Decision{Status: StatusInvalidEvidence, EvidenceSetID: document.EvidenceSetID, SceneResults: []SceneResult{}, Findings: []string{"INVALID_EVIDENCE"}}, err
	}
	return evaluate(document, policy), nil
}

func validatePolicy(policy Policy) error {
	if err := requireToken("expected_evidence_set_id", policy.ExpectedEvidenceSetID); err != nil {
		return fmt.Errorf("%w: %v", ErrInvalidPolicy, err)
	}
	if err := validateContext(policy.ExpectedContext); err != nil {
		return fmt.Errorf("%w: expected context: %v", ErrInvalidPolicy, err)
	}
	if len(policy.RequiredScenes) < MinimumRequiredSceneCount || len(policy.RequiredScenes) > HardMaxScenes {
		return fmt.Errorf("%w: required scene count must be between %d and %d", ErrInvalidPolicy, MinimumRequiredSceneCount, HardMaxScenes)
	}
	if policy.MinSteadyStateFramesPerScene < 1 || policy.MinSteadyStateFramesPerScene > HardMaxFramesPerScene ||
		policy.MaxFramesPerScene < policy.MinSteadyStateFramesPerScene || policy.MaxFramesPerScene > HardMaxFramesPerScene ||
		policy.MaxShaderEventsPerScene < 1 || policy.MaxShaderEventsPerScene > HardMaxShaderEventsPerScene {
		return fmt.Errorf("%w: scene sample bounds are invalid", ErrInvalidPolicy)
	}
	if policy.MaxDrawCallsPerFrame == 0 || policy.MaxP95DrawCallsPerFrame == 0 ||
		policy.MaxShaderCompileEventMicroseconds == 0 || policy.MaxTotalShaderCompileMicroseconds == 0 {
		return fmt.Errorf("%w: budget thresholds must be positive", ErrInvalidPolicy)
	}

	seenIDs := make(map[string]struct{}, len(policy.RequiredScenes))
	seenIdentities := make(map[string]struct{}, len(policy.RequiredScenes))
	for _, scene := range policy.RequiredScenes {
		if err := requireToken("required_scene_id", scene.SceneID); err != nil {
			return fmt.Errorf("%w: %v", ErrInvalidPolicy, err)
		}
		if !isSHA256(scene.SceneIdentitySHA256) || !isSHA256(scene.CameraIdentitySHA256) {
			return fmt.Errorf("%w: required scene identities must be exact SHA-256", ErrInvalidPolicy)
		}
		if _, exists := seenIDs[scene.SceneID]; exists {
			return fmt.Errorf("%w: duplicate required scene %q", ErrInvalidPolicy, scene.SceneID)
		}
		seenIDs[scene.SceneID] = struct{}{}
		identity := strings.ToLower(scene.SceneIdentitySHA256 + ":" + scene.CameraIdentitySHA256)
		if _, exists := seenIdentities[identity]; exists {
			return fmt.Errorf("%w: duplicate required scene identity", ErrInvalidPolicy)
		}
		seenIdentities[identity] = struct{}{}
	}
	return nil
}

func validateDocument(document Document, policy Policy) error {
	if document.SchemaVersion != SchemaVersion || document.Scope != Scope {
		return fmt.Errorf("%w: schema or scope mismatch", ErrInvalidEvidence)
	}
	if err := requireToken("evidence_set_id", document.EvidenceSetID); err != nil {
		return fmt.Errorf("%w: %v", ErrInvalidEvidence, err)
	}
	if document.EvidenceSetID != policy.ExpectedEvidenceSetID {
		return fmt.Errorf("%w: evidence-set identity drift", ErrInvalidEvidence)
	}
	if err := validateContext(document.Context); err != nil {
		return fmt.Errorf("%w: context: %v", ErrInvalidEvidence, err)
	}
	if !sameContext(document.Context, policy.ExpectedContext) {
		return fmt.Errorf("%w: evidence context does not match reviewed policy", ErrInvalidEvidence)
	}
	if !document.PrivacyRedacted {
		return fmt.Errorf("%w: privacy redaction is not attested", ErrInvalidEvidence)
	}
	if err := validateChannel(document.Channels.DrawCallCount, DrawCallMeasurementKind, DrawCallSourceClass, DrawCallUnit, DrawCallMethod); err != nil {
		return fmt.Errorf("%w: draw-call channel: %v", ErrInvalidEvidence, err)
	}
	if err := validateChannel(document.Channels.ShaderCompilationTime, ShaderMeasurementKind, ShaderSourceClass, ShaderUnit, ShaderMethod); err != nil {
		return fmt.Errorf("%w: shader-compilation channel: %v", ErrInvalidEvidence, err)
	}
	if len(document.Scenes) > len(policy.RequiredScenes) || len(document.Scenes) > HardMaxScenes {
		return fmt.Errorf("%w: scene evidence cardinality exceeds reviewed set", ErrInvalidEvidence)
	}

	required := make(map[string]SceneRequirement, len(policy.RequiredScenes))
	for _, scene := range policy.RequiredScenes {
		required[scene.SceneID] = scene
	}
	seenScenes := make(map[string]struct{}, len(document.Scenes))
	for _, scene := range document.Scenes {
		if err := requireToken("scene_id", scene.SceneID); err != nil {
			return fmt.Errorf("%w: %v", ErrInvalidEvidence, err)
		}
		expected, allowed := required[scene.SceneID]
		if !allowed {
			return fmt.Errorf("%w: unreviewed scene %q", ErrInvalidEvidence, scene.SceneID)
		}
		if _, exists := seenScenes[scene.SceneID]; exists {
			return fmt.Errorf("%w: duplicate scene evidence %q", ErrInvalidEvidence, scene.SceneID)
		}
		seenScenes[scene.SceneID] = struct{}{}
		if !strings.EqualFold(scene.SceneIdentitySHA256, expected.SceneIdentitySHA256) ||
			!strings.EqualFold(scene.CameraIdentitySHA256, expected.CameraIdentitySHA256) {
			return fmt.Errorf("%w: scene or camera identity drift for %q", ErrInvalidEvidence, scene.SceneID)
		}
		if err := validateScene(scene, policy); err != nil {
			return err
		}
	}
	return nil
}

func validateContext(context Context) error {
	for name, value := range map[string]string{
		"renderer_identity_sha256":       context.RendererIdentitySHA256,
		"configuration_identity_sha256":  context.ConfigurationIdentitySHA256,
		"profile_identity_sha256":        context.ProfileIdentitySHA256,
		"load_order_identity_sha256":     context.LoadOrderIdentitySHA256,
		"evidence_index_sha256":          context.EvidenceIndexSHA256,
		"instrument_distribution_sha256": context.Instrument.DistributionSHA256,
		"instrument_executable_sha256":   context.Instrument.ExecutableSHA256,
	} {
		if !isSHA256(value) {
			return fmt.Errorf("%s is not exact SHA-256 hex", name)
		}
	}
	if err := requireToken("instrument.tool_id", context.Instrument.ToolID); err != nil {
		return err
	}
	if err := requireToken("instrument.version", context.Instrument.Version); err != nil {
		return err
	}
	if !context.Instrument.D3D11Supported {
		return errors.New("instrument does not attest D3D11 support")
	}
	return nil
}

func validateChannel(channel MeasurementChannel, kind, source, unit, method string) error {
	if channel.MeasurementKind != kind || channel.SourceClass != source || channel.Unit != unit || channel.Method != method {
		return errors.New("measurement vocabulary mismatch")
	}
	if !channel.Direct || channel.Proxy {
		return errors.New("measurement is not direct non-proxy evidence")
	}
	return nil
}

func validateScene(scene SceneEvidence, policy Policy) error {
	if !isSHA256(scene.SceneIdentitySHA256) || !isSHA256(scene.CameraIdentitySHA256) {
		return fmt.Errorf("%w: scene identities are not exact SHA-256", ErrInvalidEvidence)
	}
	if len(scene.Frames) > policy.MaxFramesPerScene || len(scene.Frames) > HardMaxFramesPerScene {
		return fmt.Errorf("%w: scene %q exceeds frame bound", ErrInvalidEvidence, scene.SceneID)
	}
	if len(scene.ShaderCompilations) > policy.MaxShaderEventsPerScene || len(scene.ShaderCompilations) > HardMaxShaderEventsPerScene {
		return fmt.Errorf("%w: scene %q exceeds shader-event bound", ErrInvalidEvidence, scene.SceneID)
	}
	var previousFrame uint64
	for index, frame := range scene.Frames {
		if _, ok := framePhases[frame.Phase]; !ok {
			return fmt.Errorf("%w: unsupported frame phase %q", ErrInvalidEvidence, frame.Phase)
		}
		if frame.DrawCallCount == 0 {
			return fmt.Errorf("%w: draw-call sample is a zero placeholder", ErrInvalidEvidence)
		}
		if index != 0 && frame.FrameIndex <= previousFrame {
			return fmt.Errorf("%w: frame indices are not strictly increasing", ErrInvalidEvidence)
		}
		previousFrame = frame.FrameIndex
	}
	seenEvents := make(map[string]struct{}, len(scene.ShaderCompilations))
	var total uint64
	for _, event := range scene.ShaderCompilations {
		if err := requireToken("shader_event_id", event.EventID); err != nil {
			return fmt.Errorf("%w: %v", ErrInvalidEvidence, err)
		}
		if _, exists := seenEvents[event.EventID]; exists {
			return fmt.Errorf("%w: duplicate shader event %q", ErrInvalidEvidence, event.EventID)
		}
		seenEvents[event.EventID] = struct{}{}
		if _, ok := shaderStages[event.Stage]; !ok {
			return fmt.Errorf("%w: unsupported shader stage %q", ErrInvalidEvidence, event.Stage)
		}
		if _, ok := shaderPhases[event.Phase]; !ok {
			return fmt.Errorf("%w: unsupported shader phase %q", ErrInvalidEvidence, event.Phase)
		}
		if event.DurationMicroseconds == 0 {
			return fmt.Errorf("%w: shader duration is a zero placeholder", ErrInvalidEvidence)
		}
		if math.MaxUint64-total < event.DurationMicroseconds {
			return fmt.Errorf("%w: shader duration overflow", ErrInvalidEvidence)
		}
		total += event.DurationMicroseconds
	}
	return nil
}

func evaluate(document Document, policy Policy) Decision {
	decision := Decision{
		Status:        StatusPass,
		Complete:      true,
		EvidenceSetID: document.EvidenceSetID,
		SceneResults:  []SceneResult{},
		Findings:      []string{},
	}
	var runtimeFailures, incomplete, budgetFailures []string
	if !document.CaptureComplete {
		incomplete = append(incomplete, "CAPTURE_SET_INCOMPLETE")
	}

	actual := make(map[string]SceneEvidence, len(document.Scenes))
	for _, scene := range document.Scenes {
		actual[scene.SceneID] = scene
	}
	required := append([]SceneRequirement(nil), policy.RequiredScenes...)
	sort.Slice(required, func(i, j int) bool { return required[i].SceneID < required[j].SceneID })
	coldCompileObserved := false

	for _, requiredScene := range required {
		scene, exists := actual[requiredScene.SceneID]
		if !exists {
			incomplete = append(incomplete, "MISSING_SCENE:"+requiredScene.SceneID)
			continue
		}
		if !scene.CaptureComplete {
			incomplete = append(incomplete, "SCENE_CAPTURE_INCOMPLETE:"+scene.SceneID)
		}
		if !scene.DrawCallTraceComplete {
			incomplete = append(incomplete, "DRAW_CALL_TRACE_INCOMPLETE:"+scene.SceneID)
		}
		if !scene.ShaderCompilationTraceComplete {
			incomplete = append(incomplete, "SHADER_COMPILE_TRACE_INCOMPLETE:"+scene.SceneID)
		}
		if policy.RequireZeroRuntimeFaults && scene.RuntimeFaultCount != 0 {
			runtimeFailures = append(runtimeFailures, fmt.Sprintf("RUNTIME_FAULTS:%s:%d", scene.SceneID, scene.RuntimeFaultCount))
		}

		steadyDrawCalls := make([]uint64, 0, len(scene.Frames))
		var maximumDrawCalls uint64
		for _, frame := range scene.Frames {
			if frame.Phase != "STEADY_STATE" {
				continue
			}
			steadyDrawCalls = append(steadyDrawCalls, frame.DrawCallCount)
			if frame.DrawCallCount > maximumDrawCalls {
				maximumDrawCalls = frame.DrawCallCount
			}
		}
		if len(steadyDrawCalls) < policy.MinSteadyStateFramesPerScene {
			incomplete = append(incomplete, fmt.Sprintf("INSUFFICIENT_STEADY_FRAMES:%s:%d", scene.SceneID, len(steadyDrawCalls)))
		}
		p95DrawCalls := nearestRank95(steadyDrawCalls)
		if maximumDrawCalls > policy.MaxDrawCallsPerFrame {
			budgetFailures = append(budgetFailures, fmt.Sprintf("MAX_DRAW_CALLS_EXCEEDED:%s:%d", scene.SceneID, maximumDrawCalls))
		}
		if p95DrawCalls > policy.MaxP95DrawCallsPerFrame {
			budgetFailures = append(budgetFailures, fmt.Sprintf("P95_DRAW_CALLS_EXCEEDED:%s:%d", scene.SceneID, p95DrawCalls))
		}

		var maximumShaderDuration, totalShaderDuration uint64
		for _, event := range scene.ShaderCompilations {
			if event.Phase == "COLD_START" {
				coldCompileObserved = true
			}
			totalShaderDuration += event.DurationMicroseconds
			if event.DurationMicroseconds > maximumShaderDuration {
				maximumShaderDuration = event.DurationMicroseconds
			}
			if event.DurationMicroseconds > policy.MaxShaderCompileEventMicroseconds {
				budgetFailures = append(budgetFailures, fmt.Sprintf("SHADER_COMPILE_EVENT_EXCEEDED:%s:%s:%d", scene.SceneID, event.EventID, event.DurationMicroseconds))
			}
		}
		if totalShaderDuration > policy.MaxTotalShaderCompileMicroseconds {
			budgetFailures = append(budgetFailures, fmt.Sprintf("TOTAL_SHADER_COMPILE_EXCEEDED:%s:%d", scene.SceneID, totalShaderDuration))
		}
		decision.SceneResults = append(decision.SceneResults, SceneResult{
			SceneID:                          scene.SceneID,
			SteadyStateFrameCount:            len(steadyDrawCalls),
			MaximumObservedDrawCalls:         maximumDrawCalls,
			P95ObservedDrawCalls:             p95DrawCalls,
			ShaderCompileEventCount:          len(scene.ShaderCompilations),
			MaximumShaderCompileMicroseconds: maximumShaderDuration,
			TotalShaderCompileMicroseconds:   totalShaderDuration,
		})
	}
	if policy.RequireColdStartShaderCompileEvent && !coldCompileObserved {
		incomplete = append(incomplete, "NO_COLD_START_SHADER_COMPILE_EVENT")
	}

	sort.Strings(runtimeFailures)
	sort.Strings(incomplete)
	sort.Strings(budgetFailures)
	decision.Findings = append(decision.Findings, runtimeFailures...)
	decision.Findings = append(decision.Findings, incomplete...)
	decision.Findings = append(decision.Findings, budgetFailures...)

	switch {
	case len(runtimeFailures) != 0:
		decision.Status = StatusRuntimeFail
		decision.Complete = len(incomplete) == 0
	case len(incomplete) != 0:
		decision.Status = StatusEvidenceRequired
		decision.Complete = false
	case len(budgetFailures) != 0:
		decision.Status = StatusBudgetExceeded
		decision.Complete = true
	default:
		decision.Status = StatusPass
		decision.Complete = true
	}
	return decision
}

func sameContext(left, right Context) bool {
	return strings.EqualFold(left.RendererIdentitySHA256, right.RendererIdentitySHA256) &&
		strings.EqualFold(left.ConfigurationIdentitySHA256, right.ConfigurationIdentitySHA256) &&
		strings.EqualFold(left.ProfileIdentitySHA256, right.ProfileIdentitySHA256) &&
		strings.EqualFold(left.LoadOrderIdentitySHA256, right.LoadOrderIdentitySHA256) &&
		strings.EqualFold(left.EvidenceIndexSHA256, right.EvidenceIndexSHA256) &&
		left.Instrument.ToolID == right.Instrument.ToolID &&
		left.Instrument.Version == right.Instrument.Version &&
		strings.EqualFold(left.Instrument.DistributionSHA256, right.Instrument.DistributionSHA256) &&
		strings.EqualFold(left.Instrument.ExecutableSHA256, right.Instrument.ExecutableSHA256) &&
		left.Instrument.D3D11Supported == right.Instrument.D3D11Supported
}

func nearestRank95(values []uint64) uint64 {
	if len(values) == 0 {
		return 0
	}
	ordered := append([]uint64(nil), values...)
	sort.Slice(ordered, func(i, j int) bool { return ordered[i] < ordered[j] })
	rank := (95*len(ordered) + 99) / 100
	return ordered[rank-1]
}

func requireToken(name, value string) error {
	if len(value) > MaximumOpaqueIdentifierLength || !opaqueTokenPattern.MatchString(value) {
		return fmt.Errorf("%s is not a bounded opaque identifier", name)
	}
	return nil
}

func isSHA256(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, r := range value {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f') || (r >= 'A' && r <= 'F')) {
			return false
		}
	}
	return true
}

func validateShape(data []byte) error {
	var root map[string]json.RawMessage
	if err := json.Unmarshal(data, &root); err != nil || root == nil {
		return errors.New("evidence envelope must be a JSON object")
	}
	if err := exactKeys("evidence", root, topLevelKeys); err != nil {
		return err
	}
	context, err := rawObject("context", root["context"])
	if err != nil {
		return err
	}
	if err := exactKeys("context", context, contextKeys); err != nil {
		return err
	}
	instrument, err := rawObject("instrument", context["instrument"])
	if err != nil {
		return err
	}
	if err := exactKeys("instrument", instrument, instrumentKeys); err != nil {
		return err
	}
	channels, err := rawObject("channels", root["channels"])
	if err != nil {
		return err
	}
	if err := exactKeys("channels", channels, channelsKeys); err != nil {
		return err
	}
	for _, name := range channelsKeys {
		channel, err := rawObject(name, channels[name])
		if err != nil {
			return err
		}
		if err := exactKeys(name, channel, channelKeys); err != nil {
			return err
		}
	}
	var scenes []json.RawMessage
	if err := json.Unmarshal(root["scenes"], &scenes); err != nil {
		return errors.New("scenes must be an array")
	}
	if len(scenes) > HardMaxScenes {
		return fmt.Errorf("scene count exceeds %d", HardMaxScenes)
	}
	for index, rawScene := range scenes {
		name := fmt.Sprintf("scenes[%d]", index)
		scene, err := rawObject(name, rawScene)
		if err != nil {
			return err
		}
		if err := exactKeys(name, scene, sceneKeys); err != nil {
			return err
		}
		var frames []json.RawMessage
		if err := json.Unmarshal(scene["frames"], &frames); err != nil {
			return fmt.Errorf("%s.frames must be an array", name)
		}
		if len(frames) > HardMaxFramesPerScene {
			return fmt.Errorf("%s.frames exceeds %d", name, HardMaxFramesPerScene)
		}
		for frameIndex, rawFrame := range frames {
			frame, err := rawObject(fmt.Sprintf("%s.frames[%d]", name, frameIndex), rawFrame)
			if err != nil {
				return err
			}
			if err := exactKeys("frame", frame, frameKeys); err != nil {
				return err
			}
		}
		var events []json.RawMessage
		if err := json.Unmarshal(scene["shader_compilations"], &events); err != nil {
			return fmt.Errorf("%s.shader_compilations must be an array", name)
		}
		if len(events) > HardMaxShaderEventsPerScene {
			return fmt.Errorf("%s.shader_compilations exceeds %d", name, HardMaxShaderEventsPerScene)
		}
		for eventIndex, rawEvent := range events {
			event, err := rawObject(fmt.Sprintf("%s.shader_compilations[%d]", name, eventIndex), rawEvent)
			if err != nil {
				return err
			}
			if err := exactKeys("shader_compilation", event, shaderEventKeys); err != nil {
				return err
			}
		}
	}
	return nil
}

func rawObject(name string, data json.RawMessage) (map[string]json.RawMessage, error) {
	var object map[string]json.RawMessage
	if err := json.Unmarshal(data, &object); err != nil || object == nil {
		return nil, fmt.Errorf("%s must be an object", name)
	}
	return object, nil
}

func exactKeys(name string, object map[string]json.RawMessage, expected []string) error {
	allowed := make(map[string]struct{}, len(expected))
	for _, key := range expected {
		allowed[key] = struct{}{}
		if _, exists := object[key]; !exists {
			return fmt.Errorf("%s is missing field %q", name, key)
		}
	}
	if len(object) != len(expected) {
		unknown := make([]string, 0)
		for key := range object {
			if _, exists := allowed[key]; !exists {
				unknown = append(unknown, key)
			}
		}
		sort.Strings(unknown)
		if len(unknown) != 0 {
			return fmt.Errorf("%s contains unknown fields %v", name, unknown)
		}
		return fmt.Errorf("%s field cardinality mismatch", name)
	}
	return nil
}

func rejectDuplicateKeys(data []byte) error {
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.UseNumber()
	if err := walkJSONValue(dec); err != nil {
		return err
	}
	if _, err := dec.Token(); err == nil {
		return errors.New("trailing JSON value")
	} else if !errors.Is(err, io.EOF) {
		return fmt.Errorf("decode trailing JSON: %w", err)
	}
	return nil
}

func walkJSONValue(dec *json.Decoder) error {
	token, err := dec.Token()
	if err != nil {
		return fmt.Errorf("decode JSON token: %w", err)
	}
	delimiter, ok := token.(json.Delim)
	if !ok {
		return nil
	}
	switch delimiter {
	case '{':
		seen := map[string]struct{}{}
		for dec.More() {
			keyToken, err := dec.Token()
			if err != nil {
				return fmt.Errorf("decode object key: %w", err)
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("object key is not a string")
			}
			if _, exists := seen[key]; exists {
				return fmt.Errorf("duplicate JSON key %q", key)
			}
			seen[key] = struct{}{}
			if err := walkJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil {
			return fmt.Errorf("close object: %w", err)
		}
		if closeDelimiter, ok := end.(json.Delim); !ok || closeDelimiter != '}' {
			return errors.New("object did not close")
		}
	case '[':
		for dec.More() {
			if err := walkJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil {
			return fmt.Errorf("close array: %w", err)
		}
		if closeDelimiter, ok := end.(json.Delim); !ok || closeDelimiter != ']' {
			return errors.New("array did not close")
		}
	default:
		return fmt.Errorf("unexpected opening delimiter %q", delimiter)
	}
	return nil
}
