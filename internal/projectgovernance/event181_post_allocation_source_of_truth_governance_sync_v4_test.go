package projectgovernance

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	event181SyncV4ContractPath = "config/event181-post-allocation-source-of-truth-governance-sync-v4-contract.json"
	event181SyncV4ReceiptPath  = "config/event181-post-allocation-source-of-truth-governance-sync-v4-validation-receipt.json"
	event181SyncV4WorkflowPath = ".github/workflows/pr-event181-post-allocation-source-of-truth-governance-sync-v4-self-hosted-validation.yml"
	event181SyncV4TestPath     = "internal/projectgovernance/event181_post_allocation_source_of_truth_governance_sync_v4_test.go"
	event181SyncV4AgentsPath   = "AGENTS.md"
	event181SyncV4CodexPath    = ".codex/AGENTS.md"
	event181SyncV4DocPath      = "docs/PROJECT_GOVERNANCE.md"
	event181SyncV4AllocTest    = "internal/projectgovernance/event181_visual_lighting_qa_harness_allocation_v2_test.go"
	event181SyncV4PredReceipt  = "config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json"
	event181SyncV4Scope        = "DEVELOPMENT_ONLY_POST_EVENT181_ALLOCATION_SOURCE_OF_TRUTH_GOVERNANCE_SYNC_V4"
	event181SyncV4PredSHA256   = "3CAB837CE7F05877FA9CFC535F43F72FE3DF219E2553069FDC317AC8F112E2A8"
)

var event181SyncV4ContractKeys = []string{
	"allocation_registry_path", "bound_file_sha256", "canonical_input_order_required", "capture_authority_granted",
	"consumes_event_identity", "development_only", "direct_implementation_child_of_routing_required",
	"duplicate_key_rejection_required", "event181_allocation_receipt_path", "event181_allocation_receipt_sha256",
	"event181_allocation_status", "event181_phase_g_model_implementation_eligible_only_after_independent_receipt_head_revalidation",
	"event181_phase_g_model_implementation_may_start_before_receipt_head_revalidation", "event181_phase_g_model_scope",
	"event182_authorized", "exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required", "exact_validation_lanes_required", "execution_authority_granted",
	"full_repository_regression_required", "game_or_mo2_access_authorized", "go_mod_verify_required", "go_vet_required",
	"guidance_paths", "historical_predecessor_receipt_bytes_immutable_required", "latest_allocated_event",
	"mutation_authority_granted", "next_unallocated_event", "operational_capacity_consumption_authorized",
	"phase_b_real_local_capability_evidence_status", "phase_e_runtime_evidence_status", "phase_f_runtime_evidence_status",
	"phase_g_runtime_evidence_status", "predecessor_receipt_path", "predecessor_receipt_sha256", "public_release_boundary",
	"read_only_hardware_validation_required", "receipt_binding", "receipt_only_child_required",
	"registry_mirror_regression_required", "reproducible_windows_runtime_identity_required", "safety_boundary",
	"schema_version", "scope", "self_hosted_codeql_sarif_required", "static_or_synthetic_evidence_may_substitute_runtime_evidence",
	"strict_unknown_field_rejection_required", "utf16_secret_scan_required", "utf8_secret_scan_required",
	"workflow_path", "workflow_tree_equality_required",
}

var event181SyncV4ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted", "non_self_validating_receipt",
	"operational_capacity_consumption_authorized", "predecessor_receipt_sha256", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation", "safety_boundary",
	"schema_version", "scope", "status", "validation_lanes",
}

var event181SyncV4LaneKeys = []string{
	"canonical_formatting", "duplicate_key_rejection", "event182_authorized", "exact_contract_top_level_fields",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized", "go_mod_verify", "go_vet",
	"governance_registry_drift_regression", "legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"phase_b_real_local_capability_evidence", "phase_e_runtime_evidence", "phase_f_runtime_evidence", "phase_g_model_scope",
	"phase_g_runtime_evidence", "post_allocation_source_of_truth_governance_sync_v4", "predecessor_receipt_continuity",
	"read_only_hardware_validation", "reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted", "scheme_b_isolation", "self_hosted_codeql_sarif",
	"strict_unknown_field_rejection", "utf16_secret_scan", "utf8_secret_scan", "windows_race",
	"windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestEvent181PostAllocationSourceOfTruthGovernanceSyncV4ContractGuidanceAndTopology(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event181SyncV4ContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event181SyncV4StrictObject(t, raw, event181SyncV4ContractKeys)

	if event176NonOverlapString(t, m, "schema_version") != "modops.event181-post-allocation-source-of-truth-governance-sync-contract.v4" ||
		event176NonOverlapString(t, m, "scope") != event181SyncV4Scope || !event176NonOverlapBool(t, m, "development_only") ||
		event176NonOverlapBool(t, m, "consumes_event_identity") || event176NonOverlapInt(t, m, "latest_allocated_event") != 181 ||
		event176NonOverlapInt(t, m, "next_unallocated_event") != 182 || event176NonOverlapBool(t, m, "event182_authorized") {
		t.Fatal("Event181 post-allocation sync V4 identity or event boundary drifted")
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted",
		"capture_authority_granted", "mutation_authority_granted", "event181_phase_g_model_implementation_may_start_before_receipt_head_revalidation",
		"static_or_synthetic_evidence_may_substitute_runtime_evidence",
	} {
		if event176NonOverlapBool(t, m, key) {
			t.Fatalf("Event181 post-allocation sync V4 widened authority or evidence: %s", key)
		}
	}
	if event176NonOverlapString(t, m, "event181_allocation_status") != "ALLOCATED_MODEL_ONLY" ||
		event176NonOverlapString(t, m, "event181_phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		!event176NonOverlapBool(t, m, "event181_phase_g_model_implementation_eligible_only_after_independent_receipt_head_revalidation") ||
		event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, m, "phase_e_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_f_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_g_runtime_evidence_status") != "RUNTIME_UNKNOWN" {
		t.Fatal("Event181 post-allocation sync V4 evidence sequencing drifted")
	}
	if event176NonOverlapString(t, m, "predecessor_receipt_path") != event181SyncV4PredReceipt ||
		event176NonOverlapString(t, m, "event181_allocation_receipt_path") != event181SyncV4PredReceipt ||
		event176NonOverlapString(t, m, "predecessor_receipt_sha256") != event181SyncV4PredSHA256 ||
		event176NonOverlapString(t, m, "event181_allocation_receipt_sha256") != event181SyncV4PredSHA256 ||
		event176CapabilitySHA256(event176CapabilityReadFile(t, root, event181SyncV4PredReceipt)) != event181SyncV4PredSHA256 {
		t.Fatal("Event181 post-allocation sync V4 predecessor binding drifted")
	}

	for _, key := range []string{
		"direct_implementation_child_of_routing_required", "duplicate_key_rejection_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_safety_boundary_required",
		"exact_validation_lanes_required", "full_repository_regression_required", "go_mod_verify_required", "go_vet_required",
		"historical_predecessor_receipt_bytes_immutable_required", "read_only_hardware_validation_required",
		"receipt_only_child_required", "registry_mirror_regression_required", "reproducible_windows_runtime_identity_required",
		"self_hosted_codeql_sarif_required", "strict_unknown_field_rejection_required", "utf16_secret_scan_required",
		"utf8_secret_scan_required", "workflow_tree_equality_required", "canonical_input_order_required",
	} {
		if !event176NonOverlapBool(t, m, key) {
			t.Fatalf("Event181 post-allocation sync V4 validation invariant is false: %s", key)
		}
	}
	if event176NonOverlapString(t, m, "workflow_path") != event181SyncV4WorkflowPath ||
		event176NonOverlapString(t, m, "allocation_registry_path") != registryPath {
		t.Fatal("Event181 post-allocation sync V4 path binding drifted")
	}
	wantGuidance := []string{event181SyncV4AgentsPath, event181SyncV4DocPath, event181SyncV4CodexPath}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "guidance_paths"), wantGuidance) {
		t.Fatal("Event181 post-allocation sync V4 guidance path order drifted")
	}
	for _, p := range wantGuidance {
		content := event176CapabilityReadFile(t, root, p)
		event176CapabilityAssertPublicFacingPrivacyShape(t, content)
		assertEvent181SyncV4Guidance(t, p, string(content))
	}
	assertStrictRepairClosed(t, strictRepairMap(m, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(m, "public_release_boundary"))

	rb := strictRepairMap(m, "receipt_binding")
	if err := strictRepairExactKeys(rb, []string{
		"algorithm", "commit_or_workflow_ids_persisted_in_receipt", "implementation_bytes_bound_to_receipt_parent",
		"independent_receipt_head_revalidation_required", "receipt_may_not_bind_itself", "receipt_path",
	}); err != nil {
		t.Fatal(err)
	}
	if event176NonOverlapString(t, rb, "receipt_path") != event181SyncV4ReceiptPath || event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") || !event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") || event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("Event181 post-allocation sync V4 receipt binding policy drifted")
	}

	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)
	if registry.NextUnallocatedEvent != 182 || len(registry.ActiveAllocations) != 9 || registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("registry no longer reflects accepted Event181 allocation")
	}
	last := registry.ActiveAllocations[8]
	if last.TrackID != event181V2TrackID || last.FirstEvent != 181 || last.LastEvent != 181 {
		t.Fatal("registry Event181 allocation drifted")
	}

	pred := event181SyncV4StrictObject(t, event176CapabilityReadFile(t, root, event181SyncV4PredReceipt), event181V2ReceiptKeys)
	if event176NonOverlapString(t, pred, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		event176NonOverlapInt(t, pred, "event") != 181 || !event176NonOverlapBool(t, pred, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, pred, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, pred, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, pred, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("canonical Event181 allocation receipt sequencing drifted")
	}
	predLanes := strictRepairMap(pred, "validation_lanes")
	if err := strictRepairExactKeys(predLanes, event181V2LaneKeys); err != nil {
		t.Fatal(err)
	}
	assertStrictRepairClosed(t, strictRepairMap(pred, "safety_boundary"))

	predTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181SyncV4PredReceipt))
	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181SyncV4WorkflowPath))
	if len(predTouch) != 1 || len(workflowTouch) != 1 {
		t.Fatal("Event181 post-allocation sync V4 predecessor or workflow introduction is not unique")
	}
	predCommit := predTouch[0]
	routing := workflowTouch[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predCommit {
		t.Fatal("Event181 post-allocation sync V4 routing is not a direct canonical allocation receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predCommit, routing)); len(delta) != 1 || delta[0] != event181SyncV4WorkflowPath {
		t.Fatalf("Event181 post-allocation sync V4 routing is not workflow-only: %v", delta)
	}
	if gitOutput(t, root, "rev-parse", predCommit+":"+event181SyncV4PredReceipt) != gitOutput(t, root, "rev-parse", "HEAD:"+event181SyncV4PredReceipt) {
		t.Fatal("canonical Event181 allocation receipt bytes changed on descendant")
	}

	bindingRef := "HEAD"
	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181SyncV4ReceiptPath))
	if len(receiptTouch) > 1 {
		t.Fatal("Event181 post-allocation sync V4 receipt introduction is not unique")
	}
	if len(receiptTouch) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptTouch[0]))
		if len(parents) != 2 {
			t.Fatal("Event181 post-allocation sync V4 receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptTouch[0])); len(delta) != 1 || delta[0] != event181SyncV4ReceiptPath {
			t.Fatalf("Event181 post-allocation sync V4 receipt is not receipt-only: %v", delta)
		}
	}
	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("Event181 post-allocation sync V4 implementation is not one direct routing child")
	}
	wantDelta := []string{event181SyncV4AgentsPath, event181SyncV4CodexPath, event181SyncV4ContractPath, event181SyncV4DocPath, event181SyncV4TestPath, event181SyncV4AllocTest}
	gotDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(wantDelta)
	sort.Strings(gotDelta)
	if !reflect.DeepEqual(gotDelta, wantDelta) {
		t.Fatalf("Event181 post-allocation sync V4 implementation delta = %v, want %v", gotDelta, wantDelta)
	}
	workflowTree := gitOutput(t, root, "rev-parse", routing+":.github/workflows")
	if gitOutput(t, root, "rev-parse", bindingRef+":.github/workflows") != workflowTree ||
		(len(receiptTouch) == 1 && gitOutput(t, root, "rev-parse", receiptTouch[0]+":.github/workflows") != workflowTree) {
		t.Fatal("Event181 post-allocation sync V4 workflow tree drifted after routing")
	}

	bound := strictRepairMap(m, "bound_file_sha256")
	wantBound := []string{event181SyncV4WorkflowPath, event181SyncV4PredReceipt, event181SyncV4AgentsPath, event181SyncV4CodexPath, event181SyncV4DocPath, event181SyncV4TestPath, event181SyncV4AllocTest}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, p := range wantBound {
		want := event176NonOverlapString(t, bound, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, p)) != want {
			t.Fatalf("Event181 post-allocation sync V4 contract byte binding mismatch: %s", p)
		}
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event181SyncV4ReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	r := event181SyncV4StrictObject(t, receiptRaw, event181SyncV4ReceiptKeys)
	if event176NonOverlapString(t, r, "schema_version") != "modops.event181-post-allocation-source-of-truth-governance-sync-validation-receipt.v4" ||
		event176NonOverlapString(t, r, "scope") != event181SyncV4Scope || !event176NonOverlapBool(t, r, "development_only") ||
		event176NonOverlapBool(t, r, "consumes_event_identity") || event176NonOverlapString(t, r, "status") != "VALIDATED_GOVERNANCE_SYNC_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, r, "non_self_validating_receipt") || !event176NonOverlapBool(t, r, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, r, "receipt_commit_validates_itself") || !event176NonOverlapBool(t, r, "receipt_containing_head_requires_independent_revalidation") ||
		event176NonOverlapString(t, r, "predecessor_receipt_sha256") != event181SyncV4PredSHA256 {
		t.Fatal("Event181 post-allocation sync V4 receipt identity or sequencing drifted")
	}
	for _, key := range []string{"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized"} {
		if event176NonOverlapBool(t, r, key) {
			t.Fatalf("Event181 post-allocation sync V4 receipt widened authority: %s", key)
		}
	}
	files := strictRepairMap(r, "implementation_file_sha256")
	wantFiles := []string{event181SyncV4WorkflowPath, event181SyncV4PredReceipt, event181SyncV4AgentsPath, event181SyncV4CodexPath, event181SyncV4DocPath, event181SyncV4ContractPath, event181SyncV4TestPath, event181SyncV4AllocTest}
	if err := strictRepairExactKeys(files, wantFiles); err != nil {
		t.Fatal(err)
	}
	if _, ok := files[event181SyncV4ReceiptPath]; ok {
		t.Fatal("Event181 post-allocation sync V4 receipt may not bind itself")
	}
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, p)) != want {
			t.Fatalf("Event181 post-allocation sync V4 receipt-parent binding mismatch: %s", p)
		}
	}
	lanes := strictRepairMap(r, "validation_lanes")
	if err := strictRepairExactKeys(lanes, event181SyncV4LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{
		"canonical_formatting", "duplicate_key_rejection", "exact_contract_top_level_fields", "exact_head_checkout",
		"exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
		"go_mod_verify", "go_vet", "governance_registry_drift_regression", "legacy_3000_5000_scale_continuity",
		"post_allocation_source_of_truth_governance_sync_v4", "predecessor_receipt_continuity", "read_only_hardware_validation",
		"reproducible_windows_runtime_identity", "scheme_b_isolation", "self_hosted_codeql_sarif", "strict_unknown_field_rejection",
		"utf16_secret_scan", "utf8_secret_scan",
	} {
		if event176NonOverlapString(t, lanes, key) != "PASS" {
			t.Fatalf("Event181 post-allocation sync V4 receipt lane %s is not PASS", key)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_f_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_execution_capture_or_mutation_authority_granted") ||
		event176NonOverlapBool(t, lanes, "game_or_mo2_access_authorized") ||
		event176NonOverlapBool(t, lanes, "operational_capacity_consumption_authorized") || event176NonOverlapBool(t, lanes, "event182_authorized") {
		t.Fatal("Event181 post-allocation sync V4 receipt widens evidence or authority")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" &&
		(event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")) {
		t.Fatal("Event181 post-allocation sync V4 deferred race lane overclaims execution")
	}
	assertStrictRepairClosed(t, strictRepairMap(r, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(r, "public_release_boundary"))
}

func TestEvent181PostAllocationSourceOfTruthGovernanceSyncV4RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event181SyncV4ContractPath)

	duplicate := []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1))
	if _, err := strictRepairObject(duplicate, event181SyncV4ContractKeys); err == nil {
		t.Fatal("Event181 post-allocation sync V4 accepted a duplicate JSON key")
	}
	unknownTop := []byte(strings.Replace(string(raw), `"workflow_path":`, `"unknown_top_level":false,"workflow_path":`, 1))
	if _, err := strictRepairObject(unknownTop, event181SyncV4ContractKeys); err == nil {
		t.Fatal("Event181 post-allocation sync V4 accepted an unknown top-level field")
	}
	unknownSafety := []byte(strings.Replace(string(raw), `"source_promotion_authorized":`, `"unknown_authority":false,"source_promotion_authorized":`, 1))
	parsed, err := strictRepairObject(unknownSafety, event181SyncV4ContractKeys)
	if err == nil && strictRepairExactKeys(strictRepairMap(parsed, "safety_boundary"), strictRepairAuthorityKeys) == nil {
		t.Fatal("Event181 post-allocation sync V4 accepted an unknown safety-boundary field")
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event181SyncV4ReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	duplicateReceipt := []byte(strings.Replace(string(receiptRaw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1))
	if _, err := strictRepairObject(duplicateReceipt, event181SyncV4ReceiptKeys); err == nil {
		t.Fatal("Event181 post-allocation sync V4 accepted a duplicate receipt key")
	}
	unknownReceipt := []byte(strings.Replace(string(receiptRaw), `"status":`, `"unknown_receipt_field":false,"status":`, 1))
	if _, err := strictRepairObject(unknownReceipt, event181SyncV4ReceiptKeys); err == nil {
		t.Fatal("Event181 post-allocation sync V4 accepted an unknown receipt field")
	}
}

func event181SyncV4StrictObject(t *testing.T, raw []byte, keys []string) map[string]any {
	t.Helper()
	if _, err := strictRepairObject(raw, keys); err != nil {
		t.Fatal(err)
	}
	return event176NonOverlapObject(t, raw)
}

func assertEvent181SyncV4Guidance(t *testing.T, path, content string) {
	t.Helper()
	for _, required := range []string{
		"Event90", "Event181", "Event182", "OUTSTANDING_NOT_SUBSTITUTED", "RUNTIME_UNKNOWN", "SYNTHETIC_ISOLATED_ONLY",
		"config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json",
		"config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json", "scripts/check_public_privacy.py",
	} {
		if !strings.Contains(content, required) {
			t.Fatalf("%s missing required governance semantic %q", path, required)
		}
	}
}
