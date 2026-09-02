package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/effectiveauthority"
	"skyrimmodops/supervisor/internal/phasegbudgetevidence"
)

const (
	pgbeContract    = "config/post-event181-phase-g-budget-instrumentation-evidence-admission-v1-contract.json"
	pgbeRegistry    = "config/project-event-registry.json"
	pgbePredReceipt = "config/post-event181-phase-g-instrumentation-authority-envelope-v1-validation-receipt.json"
	pgbeWorkflow    = ".github/workflows/pr-post-event181-phase-g-budget-instrumentation-evidence-admission-v1-retry1-self-hosted-validation.yml"
	pgbePredHead    = "86fc4cd8ea5a67d159cba8a6a4f4672398c203df"
	pgbePredHash    = "E1C7EE6C2B45FAE819C39477376C4574B5D3BC7F791FC6369646C7BFBFA0B4D4"
)

var pgbeContractKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_path predecessor_receipt_sha256 authority_envelope_predecessor_required source_side_admission_only runtime_measurement_executed phase_g_runtime_pass_claimed phase_g_status maximum_evidence_bytes hard_limits required_metrics required_context implementation_paths validation_requirements safety_boundary public_release_boundary")

func TestPostEvent181PhaseGBudgetInstrumentationEvidenceAdmissionV1(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	contractBytes := pgbeRead(t, root, pgbeContract)
	contract, err := strictRepairObject(contractBytes, pgbeContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-phase-g-budget-instrumentation-evidence-admission-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_BUDGET_INSTRUMENTATION_EVIDENCE_ADMISSION_V1" ||
		strictRepairString(contract, "status") != "STATIC_ADMISSION_IMPLEMENTATION_PENDING" ||
		!strictRepairBool(contract, "development_only") || strictRepairBool(contract, "consumes_event_identity") {
		t.Fatal("Phase G budget evidence admission contract identity drifted")
	}
	if strictRepairString(contract, "predecessor_receipt_head") != pgbePredHead ||
		strictRepairString(contract, "predecessor_receipt_path") != pgbePredReceipt ||
		strictRepairString(contract, "predecessor_receipt_sha256") != pgbePredHash ||
		strictRepairString(contract, "phase_g_status") != "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP" {
		t.Fatal("Phase G budget evidence admission predecessor or status drifted")
	}
	for _, key := range []string{"authority_envelope_predecessor_required", "source_side_admission_only"} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("required admission control disabled: %s", key)
		}
	}
	for _, key := range []string{"runtime_measurement_executed", "phase_g_runtime_pass_claimed"} {
		if strictRepairBool(contract, key) {
			t.Fatalf("contract manufactured runtime authority or PASS: %s", key)
		}
	}

	var maximumBytes int
	if err := pgbeDecode(contract["maximum_evidence_bytes"], &maximumBytes); err != nil {
		t.Fatal(err)
	}
	if maximumBytes != phasegbudgetevidence.MaxEvidenceBytes {
		t.Fatalf("maximum evidence bytes = %d, want %d", maximumBytes, phasegbudgetevidence.MaxEvidenceBytes)
	}
	var limits struct {
		MaximumScenes                 int `json:"maximum_scenes"`
		MaximumFramesPerScene         int `json:"maximum_frames_per_scene"`
		MaximumShaderEventsPerScene   int `json:"maximum_shader_events_per_scene"`
		MinimumRequiredSceneCount     int `json:"minimum_required_scene_count"`
		MaximumOpaqueIdentifierLength int `json:"maximum_opaque_identifier_length"`
	}
	if err := pgbeDecode(contract["hard_limits"], &limits); err != nil {
		t.Fatal(err)
	}
	if limits.MaximumScenes != phasegbudgetevidence.HardMaxScenes ||
		limits.MaximumFramesPerScene != phasegbudgetevidence.HardMaxFramesPerScene ||
		limits.MaximumShaderEventsPerScene != phasegbudgetevidence.HardMaxShaderEventsPerScene ||
		limits.MinimumRequiredSceneCount != phasegbudgetevidence.MinimumRequiredSceneCount ||
		limits.MaximumOpaqueIdentifierLength != phasegbudgetevidence.MaximumOpaqueIdentifierLength {
		t.Fatal("Phase G budget evidence hard limits drifted")
	}

	var metrics struct {
		DrawCallCount struct {
			MeasurementKind           string `json:"measurement_kind"`
			SourceClass               string `json:"source_class"`
			Unit                      string `json:"unit"`
			Method                    string `json:"method"`
			DirectMeasurementRequired bool   `json:"direct_measurement_required"`
			ProxyMeasurementAllowed   bool   `json:"proxy_measurement_allowed"`
			TraceCompletenessRequired bool   `json:"trace_completeness_required"`
			PerFrameSamplesRequired   bool   `json:"per_frame_samples_required"`
		} `json:"draw_call_count"`
		ShaderCompilationTime struct {
			MeasurementKind                             string `json:"measurement_kind"`
			SourceClass                                 string `json:"source_class"`
			Unit                                        string `json:"unit"`
			Method                                      string `json:"method"`
			DirectMeasurementRequired                   bool   `json:"direct_measurement_required"`
			ProxyMeasurementAllowed                     bool   `json:"proxy_measurement_allowed"`
			TraceCompletenessRequired                   bool   `json:"trace_completeness_required"`
			ZeroEventSteadyStateAllowedOnlyWhenComplete bool   `json:"zero_event_steady_state_allowed_only_when_trace_complete"`
		} `json:"shader_compilation_time"`
	}
	if err := pgbeDecode(contract["required_metrics"], &metrics); err != nil {
		t.Fatal(err)
	}
	if metrics.DrawCallCount.MeasurementKind != phasegbudgetevidence.DrawCallMeasurementKind ||
		metrics.DrawCallCount.SourceClass != phasegbudgetevidence.DrawCallSourceClass ||
		metrics.DrawCallCount.Unit != phasegbudgetevidence.DrawCallUnit ||
		metrics.DrawCallCount.Method != phasegbudgetevidence.DrawCallMethod ||
		!metrics.DrawCallCount.DirectMeasurementRequired || metrics.DrawCallCount.ProxyMeasurementAllowed ||
		!metrics.DrawCallCount.TraceCompletenessRequired || !metrics.DrawCallCount.PerFrameSamplesRequired {
		t.Fatal("draw-call admission vocabulary drifted")
	}
	if metrics.ShaderCompilationTime.MeasurementKind != phasegbudgetevidence.ShaderMeasurementKind ||
		metrics.ShaderCompilationTime.SourceClass != phasegbudgetevidence.ShaderSourceClass ||
		metrics.ShaderCompilationTime.Unit != phasegbudgetevidence.ShaderUnit ||
		metrics.ShaderCompilationTime.Method != phasegbudgetevidence.ShaderMethod ||
		!metrics.ShaderCompilationTime.DirectMeasurementRequired || metrics.ShaderCompilationTime.ProxyMeasurementAllowed ||
		!metrics.ShaderCompilationTime.TraceCompletenessRequired || !metrics.ShaderCompilationTime.ZeroEventSteadyStateAllowedOnlyWhenComplete {
		t.Fatal("shader-compilation admission vocabulary drifted")
	}

	var requiredContext map[string]bool
	if err := pgbeDecode(contract["required_context"], &requiredContext); err != nil {
		t.Fatal(err)
	}
	if len(requiredContext) != 14 {
		t.Fatalf("required context cardinality = %d, want 14", len(requiredContext))
	}
	for key, value := range requiredContext {
		if !value {
			t.Fatalf("required context control disabled: %s", key)
		}
	}

	var paths []string
	if err := pgbeDecode(contract["implementation_paths"], &paths); err != nil {
		t.Fatal(err)
	}
	wantPaths := []string{
		"config/post-event181-phase-g-budget-instrumentation-evidence-admission-v1-contract.json",
		"internal/phasegbudgetevidence/evidence.go",
		"internal/phasegbudgetevidence/evidence_test.go",
		"internal/projectgovernance/post_event181_phase_g_budget_instrumentation_evidence_admission_v1_test.go",
	}
	sort.Strings(paths)
	sort.Strings(wantPaths)
	if strings.Join(paths, "\n") != strings.Join(wantPaths, "\n") {
		t.Fatal("implementation path set drifted")
	}

	var validation map[string]bool
	if err := pgbeDecode(contract["validation_requirements"], &validation); err != nil {
		t.Fatal(err)
	}
	if len(validation) != 18 {
		t.Fatalf("validation requirement cardinality = %d, want 18", len(validation))
	}
	for key, value := range validation {
		if !value {
			t.Fatalf("validation requirement disabled: %s", key)
		}
	}

	var contractBoundaryRaw struct {
		SafetyBoundary json.RawMessage `json:"safety_boundary"`
	}
	if err := json.Unmarshal(contractBytes, &contractBoundaryRaw); err != nil {
		t.Fatal(err)
	}
	contractBoundary, err := effectiveauthority.DecodeStrict(contractBoundaryRaw.SafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(contractBoundary) {
		t.Fatalf("contract safety boundary is not exact all-false: %v", err)
	}

	var registry struct {
		SafetyBoundary json.RawMessage `json:"safety_boundary"`
		Event182       struct {
			Allocated        bool `json:"allocated"`
			Authorized       bool `json:"authorized"`
			Executed         bool `json:"executed"`
			ImpliedNextEvent bool `json:"implied_next_event"`
		} `json:"event182"`
	}
	if err := json.Unmarshal(pgbeRead(t, root, pgbeRegistry), &registry); err != nil {
		t.Fatal(err)
	}
	registryBoundary, err := effectiveauthority.DecodeStrict(registry.SafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(registryBoundary) {
		t.Fatalf("active policy boundary is not exact all-false: %v", err)
	}
	if registry.Event182.Allocated || registry.Event182.Authorized || registry.Event182.Executed || registry.Event182.ImpliedNextEvent {
		t.Fatal("Event182 must remain unallocated and unauthorized")
	}

	predecessorBytes := pgbeRead(t, root, pgbePredReceipt)
	predecessorSum := sha256.Sum256(predecessorBytes)
	if strings.ToUpper(hex.EncodeToString(predecessorSum[:])) != pgbePredHash {
		t.Fatal("authority-envelope predecessor receipt bytes drifted")
	}
	var predecessor struct {
		CurrentEffectiveRuntimeAuthority    string `json:"current_effective_runtime_authority"`
		CurrentDirectActionAuthorized       bool   `json:"current_direct_action_authorized"`
		CurrentInstallationAuthorized       bool   `json:"current_installation_authorized"`
		CurrentRuntimeMeasurementAuthorized bool   `json:"current_runtime_measurement_authorized"`
		Event182Authorized                  bool   `json:"event182_authorized"`
	}
	if err := json.Unmarshal(predecessorBytes, &predecessor); err != nil {
		t.Fatal(err)
	}
	if predecessor.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" || predecessor.CurrentDirectActionAuthorized || predecessor.CurrentInstallationAuthorized || predecessor.CurrentRuntimeMeasurementAuthorized || predecessor.Event182Authorized {
		t.Fatal("authority-envelope predecessor no longer closes current action authority")
	}

	if _, err := phasegbudgetevidence.DecodeStrict(nil); !errors.Is(err, phasegbudgetevidence.ErrEvidenceRequired) {
		t.Fatalf("missing runtime evidence did not fail closed: %v", err)
	}
	source := string(pgbeRead(t, root, "internal/phasegbudgetevidence/evidence.go"))
	for _, prohibited := range []string{"os/exec", "syscall", "unsafe", "net/http", "path/filepath"} {
		if strings.Contains(source, prohibited) {
			t.Fatalf("source-side admission imported prohibited capability %q", prohibited)
		}
	}
	workflow := string(pgbeRead(t, root, pgbeWorkflow))
	for _, marker := range []string{"upload: never", "go test -race -count=1 ./...", "CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE"} {
		if !strings.Contains(workflow, marker) {
			t.Fatalf("validation workflow missing marker %q", marker)
		}
	}
}

func pgbeRead(t *testing.T, root, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return data
}
func pgbeDecode(value any, out any) error {
	data, err := json.Marshal(value)
	if err != nil {
		return err
	}
	return json.Unmarshal(data, out)
}
