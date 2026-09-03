package projectgovernance

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/effectiveauthority"
	"skyrimmodops/supervisor/internal/phasegsyntheticd3d11plan"
)

const pgsdpContract = "config/post-event181-phase-g-synthetic-d3d11-trace-capability-proof-plan-v1-contract.json"
const pgsdpDocument = "docs/PHASE_G_SYNTHETIC_D3D11_TRACE_CAPABILITY_PROOF_PLAN.md"
const pgsdpRegistry = "config/project-event-registry.json"
const pgsdpWorkflow = ".github/workflows/pr-post-event181-phase-g-synthetic-d3d11-trace-capability-proof-plan-v1-retry1-self-hosted-validation.yml"
const pgsdpPredReceipt = "config/post-event181-phase-g-dx11-argument-probe-redelivery-admission-v1-validation-receipt.json"
const pgsdpPredHead = "db100c7730494d433b6fa9142cff26546a627bbf"
const pgsdpPredBlob = "ca212734f5dcdda41ee74c78d23f7ddbe0112aed"
const pgsdpPredSHA256 = "1A5C2A8521E348D6541BF8FAF0CF6DC0B8C8ED5DA85F800D57DD1FCBA1D03BEA"
const pgsdpPredBytes = 6509

func TestPostEvent181PhaseGSyntheticD3D11TraceCapabilityProofPlanV1(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	contract := pgsdpJSON(t, pgsdpRead(t, root, pgsdpContract))

	pgsdpWantString(t, contract, "schema_version", "modops.post-event181-phase-g-synthetic-d3d11-trace-capability-proof-plan-contract.v1")
	pgsdpWantString(t, contract, "scope", "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_SYNTHETIC_D3D11_TRACE_CAPABILITY_PROOF_PLAN_V1")
	pgsdpWantString(t, contract, "status", phasegsyntheticd3d11plan.Status)
	pgsdpWantString(t, contract, "predecessor_receipt_head", pgsdpPredHead)
	pgsdpWantString(t, contract, "predecessor_receipt_path", pgsdpPredReceipt)
	pgsdpWantString(t, contract, "predecessor_receipt_git_blob_sha1", pgsdpPredBlob)
	pgsdpWantString(t, contract, "predecessor_receipt_sha256", pgsdpPredSHA256)
	pgsdpWantNumber(t, contract, "predecessor_receipt_bytes", pgsdpPredBytes)
	pgsdpWantString(t, contract, "next_required_evidence", phasegsyntheticd3d11plan.NextRequiredEvidence)
	pgsdpWantString(t, contract, "phase_g_runtime_status", "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP")
	pgsdpWantString(t, contract, "current_effective_runtime_authority", "ALL_FALSE")
	pgsdpWantBool(t, contract, "development_only", true)
	pgsdpWantBool(t, contract, "consumes_event_identity", false)
	pgsdpWantBool(t, contract, "receipt_only_child_required", true)
	pgsdpWantBool(t, contract, "receipt_head_revalidation_required", true)

	for _, key := range []string{
		"active_policy_modified",
		"target_implemented",
		"target_executed",
		"runtime_capture_performed",
		"synthetic_trace_performed",
		"runtime_action_authorized",
		"synthetic_trace_authorized",
		"runtime_measurement_authorized",
		"process_termination_authorized",
		"event182_authorized",
		"mod_activation_authorized",
		"loot_load_order_apply_authorized",
		"formal_profile_write_authorized",
		"production_merge_authorized",
		"source_promotion_authorized",
		"cloud_automatic_invocation_authorized",
		"public_release_authorized",
	} {
		pgsdpWantBool(t, contract, key, false)
	}

	wantPaths := []any{
		"cmd/modops-phase-g-synthetic-d3d11-trace-plan/main.go",
		"config/post-event181-phase-g-synthetic-d3d11-trace-capability-proof-plan-v1-contract.json",
		"docs/PHASE_G_SYNTHETIC_D3D11_TRACE_CAPABILITY_PROOF_PLAN.md",
		"internal/phasegsyntheticd3d11plan/plan.go",
		"internal/phasegsyntheticd3d11plan/plan_test.go",
		"internal/projectgovernance/post_event181_phase_g_synthetic_d3d11_trace_capability_proof_plan_v1_test.go",
	}
	if !reflect.DeepEqual(contract["implementation_paths"], wantPaths) {
		t.Fatalf("implementation path set drifted: got %v", contract["implementation_paths"])
	}
	validation, ok := contract["validation_requirements"].(map[string]any)
	if !ok || len(validation) != 25 {
		t.Fatalf("validation requirements invalid: %T %v", contract["validation_requirements"], contract["validation_requirements"])
	}
	for key, value := range validation {
		required, ok := value.(bool)
		if !ok || !required {
			t.Fatalf("validation requirement disabled or malformed: %s", key)
		}
	}

	plan := phasegsyntheticd3d11plan.Build()
	if err := phasegsyntheticd3d11plan.Validate(plan); err != nil {
		t.Fatalf("reviewed plan rejected: %v", err)
	}
	if plan.Target.ImplementationStatus != "REQUIRED_NOT_IMPLEMENTED" ||
		!plan.Target.SkyrimOrMO2Prohibited || !plan.Target.SKSEProhibited ||
		!plan.Target.ModProfileProhibited || !plan.Target.ProductionLoadOrderProhibited ||
		plan.Trace.DrawCallCountProvenByThisStep || plan.Trace.ShaderCompileTimingProvenByThisStep ||
		plan.Authority.SyntheticTraceAuthorized || plan.Authority.RuntimeMeasurementAuthorized ||
		plan.Authority.Event182Authorized {
		t.Fatal("reviewed plan evidence or authority boundary drifted")
	}

	registry := pgsdpJSON(t, pgsdpRead(t, root, pgsdpRegistry))
	boundaryBytes, err := json.Marshal(registry["safety_boundary"])
	if err != nil {
		t.Fatal(err)
	}
	boundary, err := effectiveauthority.DecodeStrict(boundaryBytes)
	if err != nil || !effectiveauthority.AllFalse(boundary) {
		t.Fatalf("active registry authority is not exact all-false: %v", err)
	}
	pgsdpWantNumber(t, registry, "next_unallocated_event", 182)
	allocations, ok := registry["active_allocations"].([]any)
	if !ok {
		t.Fatal("active allocation registry missing")
	}
	for index, raw := range allocations {
		allocation, ok := raw.(map[string]any)
		if !ok {
			t.Fatalf("active allocation %d has invalid shape", index)
		}
		first, firstOK := allocation["first_event"].(float64)
		last, lastOK := allocation["last_event"].(float64)
		if !firstOK || !lastOK {
			t.Fatalf("active allocation %d lacks numeric range", index)
		}
		if first <= 182 && 182 <= last {
			t.Fatalf("Event182 unexpectedly allocated by active allocation %d", index)
		}
	}
	predecessor := pgsdpJSON(t, pgsdpRead(t, root, pgsdpPredReceipt))
	pgsdpWantString(t, predecessor, "schema_version", "modops.post-event181-phase-g-dx11-argument-probe-redelivery-admission-validation-receipt.v1")
	pgsdpWantString(t, predecessor, "scope", "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_DX11_ARGUMENT_PROBE_REDELIVERY_ADMISSION_V1")
	pgsdpWantString(t, predecessor, "decision_status", "INCONCLUSIVE_PARSER_BEHAVIOR_ADMITTED")
	pgsdpWantString(t, predecessor, "current_effective_runtime_authority", "ALL_FALSE")

	documentation := string(pgsdpRead(t, root, pgsdpDocument))
	for _, marker := range []string{
		"purpose-built benign D3D11 target",
		"not Skyrim",
		"READY_FOR_SYNTHETIC_TARGET_IMPLEMENTATION",
		"would not by itself prove direct draw-call counts",
		"Current effective runtime authority remains all false.",
		"scripts/check_public_privacy.py",
	} {
		if !strings.Contains(documentation, marker) {
			t.Fatalf("public-safe documentation missing marker %q", marker)
		}
	}
	privatePattern := regexp.MustCompile(`(?i)([a-z]:\\|/home/|/users/|github\.com/|serviceprofiles|networkservice|begin [a-z ]*private key|api[_-]?key\s*[:=]|password\s*[:=]|token\s*[:=])`)
	if privatePattern.MatchString(documentation) {
		t.Fatal("public-safe documentation contains a prohibited path, account, hosting, or secret pattern")
	}

	source := string(pgsdpRead(t, root, "internal/phasegsyntheticd3d11plan/plan.go"))
	for _, prohibited := range []string{"os/exec", "syscall", "unsafe", "net/http"} {
		if strings.Contains(source, prohibited) {
			t.Fatalf("static planner imported prohibited capability %q", prohibited)
		}
	}
	workflow := string(pgsdpRead(t, root, pgsdpWorkflow))
	for _, marker := range []string{"upload: never", "go test -race -count=1 ./...", "TARGET_IMPLEMENTED=false", "SYNTHETIC_TRACE_AUTHORIZED=false", "EVENT182_AUTHORIZED=false"} {
		if !strings.Contains(workflow, marker) {
			t.Fatalf("validation workflow missing marker %q", marker)
		}
	}

	publicBoundary, ok := contract["public_release_boundary"].(map[string]any)
	if !ok {
		t.Fatal("public release boundary missing")
	}
	for _, key := range []string{
		"clean_export_without_inherited_git_history_required_before_future_public_snapshot",
		"private_evidence_directory_excluded_from_public_snapshot",
		"privacy_or_secret_finding_fails_closed",
	} {
		pgsdpWantBool(t, publicBoundary, key, true)
	}
	for _, key := range []string{
		"development_commit_identity_allowed_in_public_facing_output",
		"development_repository_identity_allowed_in_public_facing_output",
		"local_absolute_path_allowed_in_public_facing_output",
		"installation_identity_allowed_in_public_facing_output",
		"public_snapshot_authorized",
		"workflow_job_check_artifact_identity_allowed_in_public_facing_output",
	} {
		pgsdpWantBool(t, publicBoundary, key, false)
	}
	pgsdpWantString(t, publicBoundary, "required_privacy_check", "scripts/check_public_privacy.py")
}

func pgsdpRead(t *testing.T, root, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return data
}

func pgsdpJSON(t *testing.T, data []byte) map[string]any {
	t.Helper()
	var value map[string]any
	if err := json.Unmarshal(data, &value); err != nil {
		t.Fatal(err)
	}
	return value
}

func pgsdpWantString(t *testing.T, value map[string]any, key, want string) {
	t.Helper()
	got, ok := value[key].(string)
	if !ok || got != want {
		t.Fatalf("%s = %v, want %q", key, value[key], want)
	}
}

func pgsdpWantBool(t *testing.T, value map[string]any, key string, want bool) {
	t.Helper()
	got, ok := value[key].(bool)
	if !ok || got != want {
		t.Fatalf("%s = %v, want %t", key, value[key], want)
	}
}

func pgsdpWantNumber(t *testing.T, value map[string]any, key string, want int) {
	t.Helper()
	got, ok := value[key].(float64)
	if !ok || got != float64(want) {
		t.Fatalf("%s = %v, want %d", key, value[key], want)
	}
}
