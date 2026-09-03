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
	"skyrimmodops/supervisor/internal/phasegd3d11helpadmission"
)

const (
	pgdhqaContract       = "config/post-event181-phase-g-d3d11-help-query-admission-v1-contract.json"
	pgdhqaEvidence       = "private-evidence/phase-g/nsight-systems-d3d11-help-probe-v1.json"
	pgdhqaDocument       = "docs/PHASE_G_D3D11_HELP_QUERY_ADMISSION.md"
	pgdhqaRegistry       = "config/project-event-registry.json"
	pgdhqaWorkflow       = ".github/workflows/pr-post-event181-phase-g-d3d11-help-query-admission-v1-self-hosted-validation.yml"
	pgdhqaPredReceipt    = "config/post-event181-phase-g-nsight-systems-identity-admission-v1-validation-receipt.json"
	pgdhqaPredHead       = "40bd94873b4bc1c9ec5fbfb2568e32c154ad8aa9"
	pgdhqaPredBlob       = "16048f9fd8893b3c546a3b765b8f7d752b9bd4e9"
	pgdhqaEvidenceSHA256 = "9CE0BE07E5A8F7538025EDC0D19FADC4C578D8A013A22622293A7B318E4B5EFC"
	pgdhqaEvidenceBytes  = 1436
)

var pgdhqaContractKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_path predecessor_receipt_git_blob_sha1 private_evidence_path private_evidence_sha256 private_evidence_bytes private_evidence_excluded_from_public_export probe_result decision implementation_paths phase_g_runtime_status current_effective_runtime_authority active_policy_modified runtime_capture_performed synthetic_trace_performed runtime_action_authorized event182_authorized mod_activation_authorized loot_load_order_apply_authorized formal_profile_write_authorized production_merge_authorized source_promotion_authorized cloud_automatic_invocation_authorized public_release_authorized receipt_only_child_required receipt_head_revalidation_required validation_requirements public_release_boundary")

func TestPostEvent181PhaseGD3D11HelpQueryAdmissionV1(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	contractBytes := pgdhqaRead(t, root, pgdhqaContract)
	contract, err := strictRepairObject(contractBytes, pgdhqaContractKeys)
	if err != nil {
		t.Fatal(err)
	}

	if strictRepairString(contract, "schema_version") != "modops.post-event181-phase-g-d3d11-help-query-admission-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_D3D11_HELP_QUERY_ADMISSION_V1" ||
		strictRepairString(contract, "status") != phasegd3d11helpadmission.DecisionStatus ||
		!strictRepairBool(contract, "development_only") ||
		strictRepairBool(contract, "consumes_event_identity") {
		t.Fatal("Phase G D3D11 help-query admission contract identity drifted")
	}

	if strictRepairString(contract, "predecessor_receipt_head") != pgdhqaPredHead ||
		strictRepairString(contract, "predecessor_receipt_path") != pgdhqaPredReceipt ||
		strictRepairString(contract, "predecessor_receipt_git_blob_sha1") != pgdhqaPredBlob ||
		strictRepairString(contract, "private_evidence_path") != pgdhqaEvidence ||
		strictRepairString(contract, "private_evidence_sha256") != pgdhqaEvidenceSHA256 ||
		strictRepairString(contract, "phase_g_runtime_status") != "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP" ||
		strictRepairString(contract, "current_effective_runtime_authority") != "ALL_FALSE" {
		t.Fatal("Phase G D3D11 help-query predecessor, evidence, or status binding drifted")
	}

	var raw struct {
		PrivateEvidenceBytes                    int             `json:"private_evidence_bytes"`
		PrivateEvidenceExcludedFromPublicExport bool            `json:"private_evidence_excluded_from_public_export"`
		ProbeResult                             json.RawMessage `json:"probe_result"`
		Decision                                json.RawMessage `json:"decision"`
		ImplementationPaths                     []string        `json:"implementation_paths"`
		ValidationRequirements                  map[string]bool `json:"validation_requirements"`
		PublicReleaseBoundary                   map[string]any  `json:"public_release_boundary"`
	}
	if err := json.Unmarshal(contractBytes, &raw); err != nil {
		t.Fatal(err)
	}
	if raw.PrivateEvidenceBytes != pgdhqaEvidenceBytes || !raw.PrivateEvidenceExcludedFromPublicExport {
		t.Fatal("private help-query evidence byte or public-export boundary drifted")
	}

	probeKeys := strings.Fields("schema_version probe_implementation command_family status probe_stage identity_continuity signature_valid trace_help_exit_code d3d11_trace_advertised tool_directory_manifest_rechecked target_launched runtime_launched trace_captured trace_output_created game_or_mo2_accessed installation_performed network_operation_requested persistent_mutation_performed raw_help_text_persisted local_absolute_path_emitted draw_call_count_non_proxy_proven shader_compile_duration_non_proxy_proven exact_tool_qualified runtime_authority_granted synthetic_trace_authorized event182_authorized next_required_evidence")
	probeResult, err := strictRepairObject(raw.ProbeResult, probeKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(probeResult, "schema_version") != phasegd3d11helpadmission.ProbeSchemaVersion ||
		strictRepairString(probeResult, "probe_implementation") != phasegd3d11helpadmission.ProbeImplementation ||
		strictRepairString(probeResult, "command_family") != phasegd3d11helpadmission.CommandFamily ||
		strictRepairString(probeResult, "status") != phasegd3d11helpadmission.ProbeStatus ||
		strictRepairString(probeResult, "probe_stage") != phasegd3d11helpadmission.ProbeStage ||
		!strictRepairBool(probeResult, "identity_continuity") ||
		!strictRepairBool(probeResult, "signature_valid") ||
		strictRepairBool(probeResult, "d3d11_trace_advertised") ||
		strictRepairBool(probeResult, "tool_directory_manifest_rechecked") ||
		strictRepairString(probeResult, "next_required_evidence") != phasegd3d11helpadmission.ProbeNextEvidence {
		t.Fatal("sanitized help-query result mirror drifted")
	}
	var probeNumeric struct {
		TraceHelpExitCode int `json:"trace_help_exit_code"`
	}
	if err := json.Unmarshal(raw.ProbeResult, &probeNumeric); err != nil || probeNumeric.TraceHelpExitCode != 1 {
		t.Fatal("observed nonzero trace-help exit code drifted")
	}
	for _, key := range []string{
		"target_launched",
		"runtime_launched",
		"trace_captured",
		"trace_output_created",
		"game_or_mo2_accessed",
		"installation_performed",
		"network_operation_requested",
		"persistent_mutation_performed",
		"raw_help_text_persisted",
		"local_absolute_path_emitted",
		"draw_call_count_non_proxy_proven",
		"shader_compile_duration_non_proxy_proven",
		"exact_tool_qualified",
		"runtime_authority_granted",
		"synthetic_trace_authorized",
		"event182_authorized",
	} {
		if strictRepairBool(probeResult, key) {
			t.Fatalf("help-query result mirror widened a claim or authority: %s", key)
		}
	}

	decisionKeys := strings.Fields("identity_continuity trace_help_query_completed trace_help_exit_code d3d11_capability_status ready_for_exact_argument_acceptance_plan ready_for_synthetic_trace ready_for_runtime_measurement_authorization current_effective_runtime_authority runtime_action_authorized action_performed next_required_evidence")
	decision, err := strictRepairObject(raw.Decision, decisionKeys)
	if err != nil {
		t.Fatal(err)
	}
	if !strictRepairBool(decision, "identity_continuity") ||
		strictRepairBool(decision, "trace_help_query_completed") ||
		strictRepairString(decision, "d3d11_capability_status") != "UNKNOWN_QUERY_INCOMPLETE" ||
		!strictRepairBool(decision, "ready_for_exact_argument_acceptance_plan") ||
		strictRepairBool(decision, "ready_for_synthetic_trace") ||
		strictRepairBool(decision, "ready_for_runtime_measurement_authorization") ||
		strictRepairString(decision, "current_effective_runtime_authority") != "ALL_FALSE" ||
		strictRepairBool(decision, "runtime_action_authorized") ||
		strictRepairBool(decision, "action_performed") ||
		strictRepairString(decision, "next_required_evidence") != phasegd3d11helpadmission.DecisionNextStage {
		t.Fatal("help-query admission decision mirror drifted")
	}
	var decisionNumeric struct {
		TraceHelpExitCode int `json:"trace_help_exit_code"`
	}
	if err := json.Unmarshal(raw.Decision, &decisionNumeric); err != nil || decisionNumeric.TraceHelpExitCode != 1 {
		t.Fatal("decision did not preserve the exact observed exit code")
	}

	for _, key := range []string{
		"active_policy_modified",
		"runtime_capture_performed",
		"synthetic_trace_performed",
		"runtime_action_authorized",
		"event182_authorized",
		"mod_activation_authorized",
		"loot_load_order_apply_authorized",
		"formal_profile_write_authorized",
		"production_merge_authorized",
		"source_promotion_authorized",
		"cloud_automatic_invocation_authorized",
		"public_release_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("contract widened prohibited authority or claimed an action: %s", key)
		}
	}
	for _, key := range []string{"receipt_only_child_required", "receipt_head_revalidation_required"} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("required sequencing control disabled: %s", key)
		}
	}

	wantPaths := []string{
		"cmd/modops-phase-g-d3d11-help-query-admission/main.go",
		"config/post-event181-phase-g-d3d11-help-query-admission-v1-contract.json",
		"docs/PHASE_G_D3D11_HELP_QUERY_ADMISSION.md",
		"internal/phasegd3d11helpadmission/admission.go",
		"internal/phasegd3d11helpadmission/admission_test.go",
		"internal/projectgovernance/post_event181_phase_g_d3d11_help_query_admission_v1_test.go",
		"private-evidence/phase-g/nsight-systems-d3d11-help-probe-v1.json",
	}
	if !reflect.DeepEqual(raw.ImplementationPaths, wantPaths) {
		t.Fatalf("implementation path set drifted: got %v want %v", raw.ImplementationPaths, wantPaths)
	}
	if len(raw.ValidationRequirements) != 27 {
		t.Fatalf("validation requirement cardinality = %d, want 27", len(raw.ValidationRequirements))
	}
	for key, required := range raw.ValidationRequirements {
		if !required {
			t.Fatalf("validation requirement disabled: %s", key)
		}
	}

	for _, key := range []string{
		"clean_export_without_inherited_git_history_required_before_future_public_snapshot",
		"private_evidence_directory_excluded_from_public_snapshot",
		"privacy_or_secret_finding_fails_closed",
	} {
		value, ok := raw.PublicReleaseBoundary[key].(bool)
		if !ok || !value {
			t.Fatalf("public release boundary requirement disabled: %s", key)
		}
	}
	for _, key := range []string{
		"development_commit_identity_allowed_in_public_facing_output",
		"development_repository_identity_allowed_in_public_facing_output",
		"local_absolute_path_allowed_in_public_facing_output",
		"installation_identity_allowed_in_public_facing_output",
		"public_snapshot_authorized",
		"workflow_job_check_artifact_identity_allowed_in_public_facing_output",
	} {
		value, ok := raw.PublicReleaseBoundary[key].(bool)
		if !ok || value {
			t.Fatalf("public release boundary widened: %s", key)
		}
	}
	if raw.PublicReleaseBoundary["required_privacy_check"] != "scripts/check_public_privacy.py" {
		t.Fatal("public privacy-check identity drifted")
	}

	evidence := pgdhqaRead(t, root, pgdhqaEvidence)
	if len(evidence) != pgdhqaEvidenceBytes {
		t.Fatalf("private help-query evidence bytes = %d, want %d", len(evidence), pgdhqaEvidenceBytes)
	}
	evidenceDigest := sha256.Sum256(evidence)
	if strings.ToUpper(hex.EncodeToString(evidenceDigest[:])) != pgdhqaEvidenceSHA256 {
		t.Fatal("private help-query evidence SHA-256 drifted")
	}
	admission, err := phasegd3d11helpadmission.AdmitBytes(evidence)
	if err != nil {
		t.Fatalf("private help-query evidence was not admitted: %v", err)
	}
	if admission.Status != phasegd3d11helpadmission.DecisionStatus ||
		!admission.IdentityContinuity ||
		admission.TraceHelpQueryCompleted ||
		admission.TraceHelpExitCode != 1 ||
		admission.D3D11CapabilityStatus != "UNKNOWN_QUERY_INCOMPLETE" ||
		!admission.ReadyForExactArgumentAcceptancePlan ||
		admission.ReadyForSyntheticTrace ||
		admission.ReadyForRuntimeMeasurementAuthorization ||
		admission.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		admission.RuntimeActionAuthorized ||
		admission.ActionPerformed ||
		admission.NextRequiredEvidence != phasegd3d11helpadmission.DecisionNextStage {
		t.Fatalf("private help-query evidence decision drifted: %+v", admission)
	}

	privatePattern := regexp.MustCompile(`(?i)([a-z]:\\|/home/|/users/|github\.com/|serviceprofiles|networkservice|begin [a-z ]*private key|api[_-]?key\s*[:=]|password\s*[:=]|token\s*[:=])`)
	if privatePattern.Match(evidence) {
		t.Fatal("private help-query evidence contains a prohibited path, account, hosting, or secret pattern")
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
	if err := json.Unmarshal(pgdhqaRead(t, root, pgdhqaRegistry), &registry); err != nil {
		t.Fatal(err)
	}
	activeBoundary, err := effectiveauthority.DecodeStrict(registry.SafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(activeBoundary) {
		t.Fatalf("active registry authority is not exact all-false: %v", err)
	}
	if registry.Event182.Allocated || registry.Event182.Authorized || registry.Event182.Executed || registry.Event182.ImpliedNextEvent {
		t.Fatal("Event182 must remain unallocated and unauthorized")
	}

	predReceipt := pgdhqaRead(t, root, pgdhqaPredReceipt)
	var predIdentity struct {
		SchemaVersion string `json:"schema_version"`
		Scope         string `json:"scope"`
	}
	if err := json.Unmarshal(predReceipt, &predIdentity); err != nil {
		t.Fatal(err)
	}
	if predIdentity.SchemaVersion != "modops.post-event181-phase-g-nsight-systems-identity-admission-validation-receipt.v1" ||
		predIdentity.Scope != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_NSIGHT_SYSTEMS_IDENTITY_ADMISSION_V1" {
		t.Fatal("predecessor receipt identity drifted")
	}

	documentation := string(pgdhqaRead(t, root, pgdhqaDocument))
	for _, marker := range []string{
		"TRACE_HELP_QUERY_BEHAVIOR_REVIEW_REQUIRED",
		"UNKNOWN_QUERY_INCOMPLETE",
		"exact-argument acceptance probe plan",
		"scripts/check_public_privacy.py",
	} {
		if !strings.Contains(documentation, marker) {
			t.Fatalf("help-query admission documentation missing marker %q", marker)
		}
	}
	if privatePattern.MatchString(documentation) {
		t.Fatal("public-safe help-query documentation contains a private path, account, hosting, or secret pattern")
	}

	source := string(pgdhqaRead(t, root, "internal/phasegd3d11helpadmission/admission.go"))
	for _, prohibited := range []string{"os/exec", "syscall", "unsafe", "net/http"} {
		if strings.Contains(source, prohibited) {
			t.Fatalf("offline help-query admission imported prohibited capability %q", prohibited)
		}
	}
	workflow := string(pgdhqaRead(t, root, pgdhqaWorkflow))
	for _, marker := range []string{
		"upload: never",
		"go test -race -count=1 ./...",
		"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE",
		"D3D11_CAPABILITY_STATUS=UNKNOWN_QUERY_INCOMPLETE",
	} {
		if !strings.Contains(workflow, marker) {
			t.Fatalf("validation workflow missing marker %q", marker)
		}
	}
}

func pgdhqaRead(t *testing.T, root, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return data
}
