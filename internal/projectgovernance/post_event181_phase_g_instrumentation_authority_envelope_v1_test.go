package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/effectiveauthority"
	"skyrimmodops/supervisor/internal/phaseginstrumentation"
)

const (
	pgiaContract    = "config/post-event181-phase-g-instrumentation-authority-envelope-v1-contract.json"
	pgiaRegistry    = "config/project-event-registry.json"
	pgiaPredReceipt = "config/post-event181-effective-runtime-authority-ceiling-v1-validation-receipt.json"
	pgiaWorkflow    = ".github/workflows/pr-post-event181-phase-g-instrumentation-authority-envelope-v1-self-hosted-validation.yml"
	pgiaPredHash    = "06C8E1E491D3465B160F8995E3E0ADCE1315CE85CE34159FF2E925EA0F2A6B45"
	pgiaProbeHash   = "E96D866E750B070EC464E498656C9CC4835D6C51E469F7CA4EED9D07752E03B6"
)

var pgiaContractKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_path predecessor_receipt_sha256 diagnostic_probe_sha256 diagnostic_probe_classification phase_g_runtime_status target_graphics_api required_signals diagnostic_result tool_capability_requirements current_effective_safety_boundary installation_authority_boundary measurement_authority_boundary current_direct_action_authorized current_installation_authorized current_runtime_measurement_authorized event182_authorized mod_activation_authorized loot_load_order_apply_authorized formal_profile_write_authorized production_merge_authorized public_release_authorized source_promotion_authorized cloud_automatic_invocation_authorized separate_fresh_authorization_required separate_execution_gate_required separate_executor_or_invoker_required receipt_only_child_required receipt_head_revalidation_required validation_requirements public_release_boundary")

type pgiaContractDocument struct {
	RequiredSignals                 []string        `json:"required_signals"`
	DiagnosticResult                pgiaDiagnostic  `json:"diagnostic_result"`
	ToolCapabilityRequirements      map[string]bool `json:"tool_capability_requirements"`
	CurrentEffectiveSafetyBoundary  json.RawMessage `json:"current_effective_safety_boundary"`
	InstallationAuthorityBoundary   json.RawMessage `json:"installation_authority_boundary"`
	MeasurementAuthorityBoundary    json.RawMessage `json:"measurement_authority_boundary"`
	ValidationRequirements          map[string]bool `json:"validation_requirements"`
	PublicReleaseBoundary           pgiaPublic      `json:"public_release_boundary"`
	SeparateFreshAuthorization      bool            `json:"separate_fresh_authorization_required"`
	SeparateExecutionGate           bool            `json:"separate_execution_gate_required"`
	SeparateExecutorOrInvoker       bool            `json:"separate_executor_or_invoker_required"`
	ReceiptOnlyChildRequired        bool            `json:"receipt_only_child_required"`
	ReceiptHeadRevalidationRequired bool            `json:"receipt_head_revalidation_required"`
}

type pgiaDiagnostic struct {
	ActiveRuntimePolicyAllFalse             bool   `json:"active_runtime_policy_all_false"`
	DrawCallInstrumentationCandidatePresent bool   `json:"draw_call_instrumentation_candidate_present"`
	NonProxyShaderCompileDurationCapability bool   `json:"non_proxy_shader_compile_duration_capability_proven"`
	DetectedCandidateClass                  string `json:"detected_candidate_class"`
	DetectedCandidateVersion                string `json:"detected_candidate_version"`
	CandidateExecutableByteBindingAvailable bool   `json:"candidate_executable_byte_binding_available"`
	RuntimeLaunched                         bool   `json:"runtime_launched"`
	GameOrMO2Accessed                       bool   `json:"game_or_mo2_accessed"`
	InstallationPerformed                   bool   `json:"installation_performed"`
	FilesystemMutationPerformed             bool   `json:"filesystem_mutation_performed"`
	AcceptanceEvidence                      bool   `json:"acceptance_evidence"`
}

type pgiaPublic struct {
	CleanExportRequired                  bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
	DevelopmentCommitIdentityAllowed     bool   `json:"development_commit_identity_allowed_in_public_facing_output"`
	DevelopmentRepositoryIdentityAllowed bool   `json:"development_repository_identity_allowed_in_public_facing_output"`
	LocalAbsolutePathAllowed             bool   `json:"local_absolute_path_allowed_in_public_facing_output"`
	PrivacyOrSecretFindingFailsClosed    bool   `json:"privacy_or_secret_finding_fails_closed"`
	PublicSnapshotAuthorized             bool   `json:"public_snapshot_authorized"`
	RequiredPrivacyCheck                 string `json:"required_privacy_check"`
	WorkflowJobArtifactIdentityAllowed   bool   `json:"workflow_job_check_artifact_identity_allowed_in_public_facing_output"`
}

func TestPostEvent181PhaseGInstrumentationAuthorityEnvelopeV1(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	contractBytes := pgiaRead(t, root, pgiaContract)
	contractObject, err := strictRepairObject(contractBytes, pgiaContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contractObject, "schema_version") != "modops.post-event181-phase-g-instrumentation-authority-envelope-contract.v1" ||
		strictRepairString(contractObject, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_INSTRUMENTATION_AUTHORITY_ENVELOPE_V1" ||
		strictRepairString(contractObject, "status") != "WAITING_FOR_EXACT_TOOL_INSTALLATION_AUTHORIZATION" ||
		!strictRepairBool(contractObject, "development_only") || strictRepairBool(contractObject, "consumes_event_identity") {
		t.Fatal("Phase G instrumentation authority envelope identity drifted")
	}
	if strictRepairString(contractObject, "predecessor_receipt_path") != pgiaPredReceipt || strictRepairString(contractObject, "predecessor_receipt_sha256") != pgiaPredHash ||
		strictRepairString(contractObject, "diagnostic_probe_sha256") != pgiaProbeHash || strictRepairString(contractObject, "diagnostic_probe_classification") != "READ_ONLY_CAPABILITY_INVENTORY_NOT_ACCEPTANCE_EVIDENCE" ||
		strictRepairString(contractObject, "phase_g_runtime_status") != "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP" || strictRepairString(contractObject, "target_graphics_api") != phaseginstrumentation.TargetGraphicsAPI {
		t.Fatal("Phase G instrumentation authority envelope binding drifted")
	}
	for _, key := range []string{
		"current_direct_action_authorized", "current_installation_authorized", "current_runtime_measurement_authorized", "event182_authorized",
		"mod_activation_authorized", "loot_load_order_apply_authorized", "formal_profile_write_authorized", "production_merge_authorized",
		"public_release_authorized", "source_promotion_authorized", "cloud_automatic_invocation_authorized",
	} {
		if strictRepairBool(contractObject, key) {
			t.Fatalf("contract widened current authority: %s", key)
		}
	}

	var contract pgiaContractDocument
	if err := json.Unmarshal(contractBytes, &contract); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(contract.RequiredSignals, phaseginstrumentation.RequiredSignals()) {
		t.Fatal("required Phase G instrumentation signal set drifted")
	}
	if !contract.DiagnosticResult.ActiveRuntimePolicyAllFalse || contract.DiagnosticResult.DrawCallInstrumentationCandidatePresent || contract.DiagnosticResult.NonProxyShaderCompileDurationCapability ||
		contract.DiagnosticResult.DetectedCandidateClass != "NSIGHT_SYSTEMS" || contract.DiagnosticResult.DetectedCandidateVersion != "26.1.3.425" || contract.DiagnosticResult.CandidateExecutableByteBindingAvailable ||
		contract.DiagnosticResult.RuntimeLaunched || contract.DiagnosticResult.GameOrMO2Accessed || contract.DiagnosticResult.InstallationPerformed || contract.DiagnosticResult.FilesystemMutationPerformed || contract.DiagnosticResult.AcceptanceEvidence {
		t.Fatal("read-only diagnostic result was widened or reclassified")
	}
	if len(contract.ToolCapabilityRequirements) != 13 {
		t.Fatal("tool capability requirement cardinality drifted")
	}
	for key, required := range contract.ToolCapabilityRequirements {
		if !required {
			t.Fatalf("tool capability requirement disabled: %s", key)
		}
	}
	if len(contract.ValidationRequirements) != 18 {
		t.Fatal("validation requirement cardinality drifted")
	}
	for key, required := range contract.ValidationRequirements {
		if !required {
			t.Fatalf("validation requirement disabled: %s", key)
		}
	}
	if !contract.SeparateFreshAuthorization || !contract.SeparateExecutionGate || !contract.SeparateExecutorOrInvoker || !contract.ReceiptOnlyChildRequired || !contract.ReceiptHeadRevalidationRequired {
		t.Fatal("separate authorization/execution or receipt sequencing was disabled")
	}
	if !contract.PublicReleaseBoundary.CleanExportRequired || !contract.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed || contract.PublicReleaseBoundary.PublicSnapshotAuthorized ||
		contract.PublicReleaseBoundary.DevelopmentCommitIdentityAllowed || contract.PublicReleaseBoundary.DevelopmentRepositoryIdentityAllowed || contract.PublicReleaseBoundary.LocalAbsolutePathAllowed ||
		contract.PublicReleaseBoundary.WorkflowJobArtifactIdentityAllowed || contract.PublicReleaseBoundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" {
		t.Fatal("public release privacy boundary drifted")
	}

	current, err := effectiveauthority.DecodeStrict(contract.CurrentEffectiveSafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(current) {
		t.Fatalf("current effective policy is not exact all-false: %v", err)
	}
	installation, err := effectiveauthority.DecodeStrict(contract.InstallationAuthorityBoundary)
	if err != nil || installation != phaseginstrumentation.InstallationBoundary() {
		t.Fatalf("installation authority boundary drifted: %v", err)
	}
	measurement, err := effectiveauthority.DecodeStrict(contract.MeasurementAuthorityBoundary)
	if err != nil || measurement != phaseginstrumentation.MeasurementBoundary() {
		t.Fatalf("measurement authority boundary drifted: %v", err)
	}
	if err := phaseginstrumentation.ValidateExactBoundary(phaseginstrumentation.StageInstallation, installation); err != nil {
		t.Fatal(err)
	}
	if err := phaseginstrumentation.ValidateExactBoundary(phaseginstrumentation.StageMeasurement, measurement); err != nil {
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
	if err := json.Unmarshal(pgiaRead(t, root, pgiaRegistry), &registry); err != nil {
		t.Fatal(err)
	}
	active, err := effectiveauthority.DecodeStrict(registry.SafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(active) {
		t.Fatalf("active registry policy is not exact all-false: %v", err)
	}
	if registry.Event182.Allocated || registry.Event182.Authorized || registry.Event182.Executed || registry.Event182.ImpliedNextEvent {
		t.Fatal("Event182 must remain unallocated and unauthorized")
	}
	envelope, err := phaseginstrumentation.BuildEnvelope(active, phaseginstrumentation.ToolCapability{})
	if err != nil {
		t.Fatal(err)
	}
	if envelope.Status != phaseginstrumentation.StatusCurrentPolicyClosed || !envelope.CurrentPolicyAllFalse || envelope.DirectActionAuthorized || envelope.ActionPerformed || envelope.Event182Authorized {
		t.Fatal("current all-false authority escaped the envelope")
	}

	predBytes := pgiaRead(t, root, pgiaPredReceipt)
	predDigest := sha256.Sum256(predBytes)
	if strings.ToUpper(hex.EncodeToString(predDigest[:])) != pgiaPredHash {
		t.Fatal("predecessor authority-ceiling receipt bytes drifted")
	}
	workflow := string(pgiaRead(t, root, pgiaWorkflow))
	for _, marker := range []string{
		"upload: never",
		"go test -count=1 ./internal/phaseginstrumentation",
		"TestPostEvent181PhaseGInstrumentationAuthorityEnvelopeV1",
		"go test -race -count=1 ./...",
		"EVENT182_AUTHORIZED=false",
	} {
		if !strings.Contains(workflow, marker) {
			t.Fatalf("validation workflow missing marker %q", marker)
		}
	}
	if strings.Contains(workflow, "upload: always") {
		t.Fatal("validation workflow depends on server SARIF upload")
	}
}

func pgiaRead(t *testing.T, root, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return data
}
