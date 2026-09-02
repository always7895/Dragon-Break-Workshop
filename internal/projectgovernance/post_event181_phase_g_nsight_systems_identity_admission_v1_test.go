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
	"skyrimmodops/supervisor/internal/phasegtoolidentity"
)

const (
	pgnsiaContract       = "config/post-event181-phase-g-nsight-systems-identity-admission-v1-contract.json"
	pgnsiaEvidence       = "private-evidence/phase-g/nsight-systems-tool-identity-probe-v3.json"
	pgnsiaDocument       = "docs/PHASE_G_NSIGHT_SYSTEMS_IDENTITY_ADMISSION.md"
	pgnsiaRegistry       = "config/project-event-registry.json"
	pgnsiaWorkflow       = ".github/workflows/pr-post-event181-phase-g-nsight-systems-identity-admission-v1-self-hosted-validation.yml"
	pgnsiaPredReceipt    = "config/post-event181-phase-g-local-windows-evidence-collection-plan-v1-validation-receipt.json"
	pgnsiaPredHead       = "18eccb59a34411417448c69429fd90866182c04f"
	pgnsiaPredBlob       = "ec945a12ce53099fb0133a53080336c044f74401"
	pgnsiaEvidenceSHA256 = "1E4312C601B8219066E690550D02D9603C9A75E83418E441067A7906C48153B7"
	pgnsiaEvidenceBytes  = 1408
)

var pgnsiaContractKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_path predecessor_receipt_git_blob_sha1 private_evidence_path private_evidence_sha256 private_evidence_bytes private_evidence_excluded_from_public_export probe_result decision implementation_paths phase_g_runtime_status current_effective_runtime_authority active_policy_modified runtime_capture_performed synthetic_trace_performed runtime_action_authorized event182_authorized mod_activation_authorized loot_load_order_apply_authorized formal_profile_write_authorized production_merge_authorized source_promotion_authorized cloud_automatic_invocation_authorized public_release_authorized receipt_only_child_required receipt_head_revalidation_required validation_requirements public_release_boundary")

func TestPostEvent181PhaseGNsightSystemsIdentityAdmissionV1(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	contractBytes := pgnsiaRead(t, root, pgnsiaContract)
	contract, err := strictRepairObject(contractBytes, pgnsiaContractKeys)
	if err != nil {
		t.Fatal(err)
	}

	if strictRepairString(contract, "schema_version") != "modops.post-event181-phase-g-nsight-systems-identity-admission-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_NSIGHT_SYSTEMS_IDENTITY_ADMISSION_V1" ||
		strictRepairString(contract, "status") != phasegtoolidentity.StatusIdentityAdmitted ||
		!strictRepairBool(contract, "development_only") ||
		strictRepairBool(contract, "consumes_event_identity") {
		t.Fatal("Phase G Nsight identity-admission contract identity drifted")
	}

	if strictRepairString(contract, "predecessor_receipt_head") != pgnsiaPredHead ||
		strictRepairString(contract, "predecessor_receipt_path") != pgnsiaPredReceipt ||
		strictRepairString(contract, "predecessor_receipt_git_blob_sha1") != pgnsiaPredBlob ||
		strictRepairString(contract, "private_evidence_path") != pgnsiaEvidence ||
		strictRepairString(contract, "private_evidence_sha256") != pgnsiaEvidenceSHA256 ||
		strictRepairString(contract, "phase_g_runtime_status") != "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP" ||
		strictRepairString(contract, "current_effective_runtime_authority") != "ALL_FALSE" {
		t.Fatal("Phase G Nsight identity-admission predecessor, evidence, or status binding drifted")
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
	if raw.PrivateEvidenceBytes != pgnsiaEvidenceBytes || !raw.PrivateEvidenceExcludedFromPublicExport {
		t.Fatal("private evidence byte or public-export boundary drifted")
	}

	probeKeys := strings.Fields("schema_version probe_implementation tool_class candidate_count selected_target_windows_x64 cli_version executable_sha256 tool_directory_manifest_sha256 tool_directory_file_count tool_directory_total_bytes signer_certificate_sha256 signature_status signature_valid profile_help_sha256 version_query_exit_code profile_help_exit_code d3d11_trace_advertised runtime_launched trace_captured game_or_mo2_accessed installation_performed network_operation_requested local_absolute_path_emitted draw_call_count_non_proxy_proven shader_compile_duration_non_proxy_proven next_required_evidence")
	probeResult, err := strictRepairObject(raw.ProbeResult, probeKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(probeResult, "schema_version") != phasegtoolidentity.ProbeSchemaVersion ||
		strictRepairString(probeResult, "probe_implementation") != phasegtoolidentity.ProbeImplementation ||
		strictRepairString(probeResult, "tool_class") != phasegtoolidentity.ToolClass ||
		strictRepairString(probeResult, "next_required_evidence") != phasegtoolidentity.NextEvidence ||
		strictRepairBool(probeResult, "d3d11_trace_advertised") ||
		!strictRepairBool(probeResult, "selected_target_windows_x64") ||
		!strictRepairBool(probeResult, "signature_valid") {
		t.Fatal("sanitized probe-result mirror drifted")
	}
	for _, key := range []string{
		"runtime_launched",
		"trace_captured",
		"game_or_mo2_accessed",
		"installation_performed",
		"network_operation_requested",
		"local_absolute_path_emitted",
		"draw_call_count_non_proxy_proven",
		"shader_compile_duration_non_proxy_proven",
	} {
		if strictRepairBool(probeResult, key) {
			t.Fatalf("probe-result mirror widened evidence claims: %s", key)
		}
	}

	decisionKeys := strings.Fields("identity_admitted exact_tool_qualified ready_for_synthetic_capability_proof ready_for_runtime_measurement_authorization current_effective_runtime_authority runtime_action_authorized action_performed next_required_evidence d3d11_help_advertisement_is_not_capability_proof d3d11_help_not_advertised_preserved")
	decision, err := strictRepairObject(raw.Decision, decisionKeys)
	if err != nil {
		t.Fatal(err)
	}
	if !strictRepairBool(decision, "identity_admitted") ||
		strictRepairBool(decision, "exact_tool_qualified") ||
		!strictRepairBool(decision, "ready_for_synthetic_capability_proof") ||
		strictRepairBool(decision, "ready_for_runtime_measurement_authorization") ||
		strictRepairString(decision, "current_effective_runtime_authority") != "ALL_FALSE" ||
		strictRepairBool(decision, "runtime_action_authorized") ||
		strictRepairBool(decision, "action_performed") ||
		strictRepairString(decision, "next_required_evidence") != phasegtoolidentity.NextEvidence ||
		!strictRepairBool(decision, "d3d11_help_advertisement_is_not_capability_proof") ||
		!strictRepairBool(decision, "d3d11_help_not_advertised_preserved") {
		t.Fatal("identity-admission decision mirror drifted")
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
		"cmd/modops-phase-g-tool-identity-admission/main.go",
		"config/post-event181-phase-g-nsight-systems-identity-admission-v1-contract.json",
		"docs/PHASE_G_NSIGHT_SYSTEMS_IDENTITY_ADMISSION.md",
		"internal/phasegtoolidentity/admission.go",
		"internal/phasegtoolidentity/admission_test.go",
		"internal/projectgovernance/post_event181_phase_g_nsight_systems_identity_admission_v1_test.go",
		"private-evidence/phase-g/nsight-systems-tool-identity-probe-v3.json",
	}
	if !reflect.DeepEqual(raw.ImplementationPaths, wantPaths) {
		t.Fatalf("implementation path set drifted: got %v want %v", raw.ImplementationPaths, wantPaths)
	}
	if len(raw.ValidationRequirements) != 26 {
		t.Fatalf("validation requirement cardinality = %d, want 26", len(raw.ValidationRequirements))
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

	evidence := pgnsiaRead(t, root, pgnsiaEvidence)
	if len(evidence) != pgnsiaEvidenceBytes {
		t.Fatalf("private evidence bytes = %d, want %d", len(evidence), pgnsiaEvidenceBytes)
	}
	evidenceDigest := sha256.Sum256(evidence)
	if strings.ToUpper(hex.EncodeToString(evidenceDigest[:])) != pgnsiaEvidenceSHA256 {
		t.Fatal("private Phase G tool-identity evidence SHA-256 drifted")
	}
	admission, err := phasegtoolidentity.AdmitBytes(evidence)
	if err != nil {
		t.Fatalf("private identity evidence was not admitted: %v", err)
	}
	if admission.Status != phasegtoolidentity.StatusIdentityAdmitted ||
		!admission.IdentityAdmitted ||
		admission.ExactToolQualified ||
		!admission.ReadyForSyntheticCapabilityProof ||
		admission.ReadyForRuntimeMeasurementAuthorization ||
		admission.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		admission.RuntimeActionAuthorized ||
		admission.ActionPerformed ||
		admission.NextRequiredEvidence != phasegtoolidentity.NextEvidence ||
		admission.D3D11HelpAdvertised {
		t.Fatalf("private identity evidence decision drifted: %+v", admission)
	}

	privatePattern := regexp.MustCompile(`(?i)([a-z]:\\|/home/|/users/|github\.com/|serviceprofiles|networkservice|begin [a-z ]*private key|api[_-]?key\s*[:=]|password\s*[:=]|token\s*[:=])`)
	if privatePattern.Match(evidence) {
		t.Fatal("private identity evidence contains a prohibited path, account, hosting, or secret pattern")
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
	if err := json.Unmarshal(pgnsiaRead(t, root, pgnsiaRegistry), &registry); err != nil {
		t.Fatal(err)
	}
	activeBoundary, err := effectiveauthority.DecodeStrict(registry.SafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(activeBoundary) {
		t.Fatalf("active registry authority is not exact all-false: %v", err)
	}
	if registry.Event182.Allocated || registry.Event182.Authorized || registry.Event182.Executed || registry.Event182.ImpliedNextEvent {
		t.Fatal("Event182 must remain unallocated and unauthorized")
	}

	predReceipt := pgnsiaRead(t, root, pgnsiaPredReceipt)
	if len(predReceipt) == 0 {
		t.Fatal("predecessor receipt is empty")
	}
	var predIdentity struct {
		SchemaVersion string `json:"schema_version"`
		Scope         string `json:"scope"`
	}
	if err := json.Unmarshal(predReceipt, &predIdentity); err != nil {
		t.Fatal(err)
	}
	if predIdentity.SchemaVersion != "modops.post-event181-phase-g-local-windows-evidence-collection-plan-validation-receipt.v1" ||
		predIdentity.Scope != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_LOCAL_WINDOWS_EVIDENCE_COLLECTION_PLAN_V1" {
		t.Fatal("predecessor receipt identity drifted")
	}

	documentation := string(pgnsiaRead(t, root, pgnsiaDocument))
	for _, marker := range []string{
		"IDENTITY_ADMITTED_CAPABILITY_PROOF_REQUIRED",
		"did not advertise D3D11",
		"did not prove direct non-proxy draw-call counts",
		"ALL_FALSE",
		"scripts/check_public_privacy.py",
	} {
		if !strings.Contains(documentation, marker) {
			t.Fatalf("public-safe identity-admission document missing marker %q", marker)
		}
	}
	publicPrivatePattern := regexp.MustCompile(`(?i)([a-z]:\\|/home/|/users/|github\.com/|[0-9a-f]{40}|[0-9a-f]{64}|workflow[_ -]?run[_ -]?id|job[_ -]?id|artifact[_ -]?id)`)
	if publicPrivatePattern.MatchString(documentation) {
		t.Fatal("public-safe identity-admission document contains a private path, identity, or development evidence identifier")
	}

	coreSource := string(pgnsiaRead(t, root, "internal/phasegtoolidentity/admission.go"))
	for _, prohibited := range []string{`"os"`, "os/exec", "net/http", "syscall", "unsafe"} {
		if strings.Contains(coreSource, prohibited) {
			t.Fatalf("pure identity-admission package imported prohibited capability %q", prohibited)
		}
	}

	workflow := string(pgnsiaRead(t, root, pgnsiaWorkflow))
	for _, marker := range []string{
		"upload: never",
		"go test -count=1 ./internal/phasegtoolidentity",
		"TestPostEvent181PhaseGNsightSystemsIdentityAdmissionV1",
		"go test -race -count=1 ./...",
		"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE",
		"EXACT_TOOL_QUALIFIED=false",
		"SYNTHETIC_TRACE_PERFORMED=false",
	} {
		if !strings.Contains(workflow, marker) {
			t.Fatalf("validation workflow missing marker %q", marker)
		}
	}
	if strings.Contains(workflow, "upload: always") || strings.Contains(workflow, "security-events: write") {
		t.Fatal("validation workflow widened authority or requires server SARIF upload")
	}
}

func pgnsiaRead(t *testing.T, root, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return data
}
