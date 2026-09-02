package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/effectiveauthority"
	"skyrimmodops/supervisor/internal/phaseginstrumentation"
	"skyrimmodops/supervisor/internal/phaseglocalcaptureplan"
)

const (
	pglwContract    = "config/post-event181-phase-g-local-windows-evidence-collection-plan-v1-contract.json"
	pglwRegistry    = "config/project-event-registry.json"
	pglwPredReceipt = "config/post-event181-phase-g-budget-instrumentation-evidence-admission-v1-validation-receipt.json"
	pglwWorkflow    = ".github/workflows/pr-post-event181-phase-g-local-windows-evidence-collection-plan-v1-retry1-self-hosted-validation.yml"
	pglwDocument    = "docs/PHASE_G_LOCAL_WINDOWS_EVIDENCE_COLLECTION_PLAN.md"
	pglwPredHead    = "e08601bec30ef10ea9abed5e37b986f3431b78a8"
	pglwPredBlob    = "639bc88bb44339f2cd2c2f3d7a59b1fdf45cdaba"
	pglwPredHash    = "D9E237F776F26168D0CF175173DC168342FE7EE545F48C3D30AA9319821156C5"
)

var pglwContractKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_path predecessor_receipt_git_blob_sha1 predecessor_receipt_sha256 phase_g_status current_exact_tool_qualified runtime_capture_performed active_policy_modified direct_action_authorized event182_authorized plan_requirements implementation_paths current_effective_safety_boundary proposed_measurement_boundary separate_fresh_authorization_required separate_execution_gate_required separate_executor_or_invoker_required receipt_only_child_required receipt_head_revalidation_required validation_requirements public_release_boundary")

func TestPostEvent181PhaseGLocalWindowsEvidenceCollectionPlanV1(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	contractBytes := pglwRead(t, root, pglwContract)
	contract, err := strictRepairObject(contractBytes, pglwContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-phase-g-local-windows-evidence-collection-plan-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_LOCAL_WINDOWS_EVIDENCE_COLLECTION_PLAN_V1" ||
		strictRepairString(contract, "status") != "BLOCKED_PENDING_EXACT_TOOL_QUALIFICATION" ||
		!strictRepairBool(contract, "development_only") || strictRepairBool(contract, "consumes_event_identity") {
		t.Fatal("Phase G local collection-plan contract identity drifted")
	}
	if strictRepairString(contract, "predecessor_receipt_head") != pglwPredHead ||
		strictRepairString(contract, "predecessor_receipt_path") != pglwPredReceipt ||
		strictRepairString(contract, "predecessor_receipt_git_blob_sha1") != pglwPredBlob ||
		strictRepairString(contract, "predecessor_receipt_sha256") != pglwPredHash ||
		strictRepairString(contract, "phase_g_status") != "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP" {
		t.Fatal("Phase G local collection-plan predecessor or status binding drifted")
	}
	for _, key := range []string{"current_exact_tool_qualified", "runtime_capture_performed", "active_policy_modified", "direct_action_authorized", "event182_authorized"} {
		if strictRepairBool(contract, key) {
			t.Fatalf("contract falsely widened or claimed runtime state: %s", key)
		}
	}
	for _, key := range []string{"separate_fresh_authorization_required", "separate_execution_gate_required", "separate_executor_or_invoker_required", "receipt_only_child_required", "receipt_head_revalidation_required"} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("required sequencing control disabled: %s", key)
		}
	}

	planRequirementKeys := strings.Fields("target_graphics_api draw_call_measurement_method shader_compile_measurement_method minimum_scene_count maximum_scene_count opaque_identifiers_only human_visible_preflight_required explicit_interactive_start_required byte_binding_required private_evidence_only network_transfer_authorized rollback_hash_proof_required no_persistent_system_mutation no_config_or_driver_mutation no_save_or_cosave_mutation no_shader_or_postprocess_injection no_background_automatic_invocation")
	var contractNested struct {
		PlanRequirements json.RawMessage `json:"plan_requirements"`
	}
	if err := json.Unmarshal(contractBytes, &contractNested); err != nil {
		t.Fatal(err)
	}
	planRequirements, err := strictRepairObject(contractNested.PlanRequirements, planRequirementKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(planRequirements, "target_graphics_api") != phaseginstrumentation.TargetGraphicsAPI ||
		strictRepairString(planRequirements, "draw_call_measurement_method") != phaseginstrumentation.DrawCallEvidenceNonProxy ||
		strictRepairString(planRequirements, "shader_compile_measurement_method") != phaseginstrumentation.ShaderTimeEvidenceNonProxy {
		t.Fatal("Phase G direct measurement method contract drifted")
	}
	for _, key := range []string{"opaque_identifiers_only", "human_visible_preflight_required", "explicit_interactive_start_required", "byte_binding_required", "private_evidence_only", "rollback_hash_proof_required", "no_persistent_system_mutation", "no_config_or_driver_mutation", "no_save_or_cosave_mutation", "no_shader_or_postprocess_injection", "no_background_automatic_invocation"} {
		if !strictRepairBool(planRequirements, key) {
			t.Fatalf("required collection-plan control disabled: %s", key)
		}
	}
	if strictRepairBool(planRequirements, "network_transfer_authorized") {
		t.Fatal("collection plan authorized network transfer")
	}
	var planRequirementRaw map[string]json.RawMessage
	if err := json.Unmarshal(contractNested.PlanRequirements, &planRequirementRaw); err != nil {
		t.Fatal(err)
	}
	var minimumScenes, maximumScenes int
	if err := json.Unmarshal(planRequirementRaw["minimum_scene_count"], &minimumScenes); err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(planRequirementRaw["maximum_scene_count"], &maximumScenes); err != nil {
		t.Fatal(err)
	}
	if minimumScenes != phaseglocalcaptureplan.MinSceneCount || maximumScenes != phaseglocalcaptureplan.MaxSceneCount {
		t.Fatal("scene matrix bounds drifted")
	}

	var raw struct {
		ImplementationPaths            []string        `json:"implementation_paths"`
		CurrentEffectiveSafetyBoundary json.RawMessage `json:"current_effective_safety_boundary"`
		ProposedMeasurementBoundary    json.RawMessage `json:"proposed_measurement_boundary"`
		ValidationRequirements         map[string]bool `json:"validation_requirements"`
		PublicReleaseBoundary          map[string]any  `json:"public_release_boundary"`
	}
	if err := json.Unmarshal(contractBytes, &raw); err != nil {
		t.Fatal(err)
	}
	wantPaths := []string{
		"cmd/modops-phase-g-local-capture-plan/main.go",
		"config/post-event181-phase-g-local-windows-evidence-collection-plan-v1-contract.json",
		"docs/PHASE_G_LOCAL_WINDOWS_EVIDENCE_COLLECTION_PLAN.md",
		"internal/phaseglocalcaptureplan/plan.go",
		"internal/phaseglocalcaptureplan/plan_test.go",
		"internal/projectgovernance/post_event181_phase_g_local_windows_evidence_collection_plan_v1_test.go",
	}
	if !reflect.DeepEqual(raw.ImplementationPaths, wantPaths) {
		t.Fatalf("implementation path set drifted: got %v want %v", raw.ImplementationPaths, wantPaths)
	}
	if len(raw.ValidationRequirements) != 22 {
		t.Fatalf("validation requirement cardinality = %d, want 22", len(raw.ValidationRequirements))
	}
	for key, required := range raw.ValidationRequirements {
		if !required {
			t.Fatalf("validation requirement disabled: %s", key)
		}
	}

	currentBoundary, err := effectiveauthority.DecodeStrict(raw.CurrentEffectiveSafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(currentBoundary) {
		t.Fatalf("contract current authority is not exact all-false: %v", err)
	}
	measurementBoundary, err := effectiveauthority.DecodeStrict(raw.ProposedMeasurementBoundary)
	if err != nil || measurementBoundary != phaseginstrumentation.MeasurementBoundary() {
		t.Fatalf("proposed measurement boundary drifted: %v", err)
	}
	if err := phaseginstrumentation.ValidateExactBoundary(phaseginstrumentation.StageMeasurement, measurementBoundary); err != nil {
		t.Fatal(err)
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
	if err := json.Unmarshal(pglwRead(t, root, pglwRegistry), &registry); err != nil {
		t.Fatal(err)
	}
	activeBoundary, err := effectiveauthority.DecodeStrict(registry.SafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(activeBoundary) {
		t.Fatalf("active registry authority is not exact all-false: %v", err)
	}
	if registry.Event182.Allocated || registry.Event182.Authorized || registry.Event182.Executed || registry.Event182.ImpliedNextEvent {
		t.Fatal("Event182 must remain unallocated and unauthorized")
	}

	blockedRequest := phaseglocalcaptureplan.Request{
		SchemaVersion: phaseglocalcaptureplan.SchemaVersion,
		Scope:         phaseglocalcaptureplan.Scope,
		PlanID:        "phase-g-plan-governance-001",
		EvidenceSetID: "phase-g-evidence-governance-001",
		Tool:          phaseginstrumentation.ToolCapability{},
		SceneIDs: []string{
			"scene-city-governance-001",
			"scene-dungeon-governance-001",
			"scene-interior-governance-001",
			"scene-wilderness-governance-001",
		},
		Output: phaseglocalcaptureplan.OutputPlan{
			DestinationID:       "private-evidence-governance-001",
			ByteBindingRequired: true,
			ManifestRequired:    true,
			PrivateEvidenceOnly: true,
		},
		Privacy: phaseglocalcaptureplan.PrivacyPlan{
			RedactionRequired:                     true,
			AbsolutePathsProhibited:               true,
			OSAccountNamesProhibited:              true,
			DevelopmentIdentityProhibited:         true,
			InstallationIdentifiersProhibited:     true,
			WorkflowIdentifiersProhibited:         true,
			SecretsAndEnvironmentValuesProhibited: true,
		},
		HumanPreflight: phaseglocalcaptureplan.HumanPreflight{
			VisibleSummaryRequired:           true,
			ExplicitInteractiveStartRequired: true,
			NoBackgroundAutomaticInvocation:  true,
			AbortBeforeMutationOnMismatch:    true,
		},
		Rollback: phaseglocalcaptureplan.RollbackPlan{
			DisposableWorkspaceRequired:         true,
			OriginalConfigurationHashRequired:   true,
			FinalConfigurationHashMatchRequired: true,
			DriverStateUnchangedRequired:        true,
			ShaderStateUnchangedRequired:        true,
			SaveStateUnchangedRequired:          true,
			NoPersistentServiceRequired:         true,
		},
		ActivePolicy:                activeBoundary,
		ProposedMeasurementBoundary: measurementBoundary,
	}
	decision, err := phaseglocalcaptureplan.Build(blockedRequest)
	if err != nil || decision.Status != phaseglocalcaptureplan.StatusBlockedNoQualifiedTool || decision.ReadyForSeparateAuthorization || decision.DirectActionAuthorized || decision.ActionPerformed {
		t.Fatalf("current absent-tool state did not remain fail closed: decision=%+v err=%v", decision, err)
	}

	predBytes := pglwRead(t, root, pglwPredReceipt)
	predDigest := sha256.Sum256(predBytes)
	if strings.ToUpper(hex.EncodeToString(predDigest[:])) != pglwPredHash {
		t.Fatal("predecessor Phase G evidence-admission receipt bytes drifted")
	}

	documentation := string(pglwRead(t, root, pglwDocument))
	for _, marker := range []string{
		"BLOCKED",
		"D3D11",
		"API_EVENT_COUNT_NON_PROXY",
		"DRIVER_OR_RUNTIME_COMPILE_DURATION_NON_PROXY",
		"scripts/check_public_privacy.py",
	} {
		if !strings.Contains(documentation, marker) {
			t.Fatalf("public-safe collection-plan document missing marker %q", marker)
		}
	}
	privatePattern := regexp.MustCompile(`(?i)([a-z]:\\|/home/|/users/|github\.com/|[0-9a-f]{40}|workflow[_ -]?run[_ -]?id|job[_ -]?id|artifact[_ -]?id)`)
	if privatePattern.MatchString(documentation) {
		t.Fatal("public-safe collection-plan document contains a private path, identity, or development evidence identifier")
	}

	coreSource := string(pglwRead(t, root, "internal/phaseglocalcaptureplan/plan.go"))
	for _, prohibited := range []string{"\"os\"", "os/exec", "net/http", "syscall", "unsafe"} {
		if strings.Contains(coreSource, prohibited) {
			t.Fatalf("pure collection-plan package imported prohibited capability %q", prohibited)
		}
	}
	workflow := string(pglwRead(t, root, pglwWorkflow))
	for _, marker := range []string{
		"upload: never",
		"go test -count=1 ./internal/phaseglocalcaptureplan",
		"TestPostEvent181PhaseGLocalWindowsEvidenceCollectionPlanV1",
		"go test -race -count=1 ./...",
		"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE",
		"PHASE_G_RUNTIME_CAPTURE_AUTHORIZED=false",
	} {
		if !strings.Contains(workflow, marker) {
			t.Fatalf("validation workflow missing marker %q", marker)
		}
	}
	if strings.Contains(workflow, "upload: always") || strings.Contains(workflow, "security-events: write") {
		t.Fatal("validation workflow widened authority or requires server SARIF upload")
	}
}

func pglwRead(t *testing.T, root, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return data
}
