package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"sort"
	"strings"
	"testing"
)

const (
	dgcsContract = "config/post-event181-development-governance-closure-sync-v1-contract.json"
	dgcsReceipt  = "config/post-event181-development-governance-closure-sync-v1-validation-receipt.json"
	dgcsWorkflow = ".github/workflows/pr-post-event181-development-governance-closure-sync-v1-self-hosted-validation.yml"
	dgcsTest     = "internal/projectgovernance/post_event181_development_governance_closure_sync_v1_test.go"
	dgcsDoc      = "docs/PROJECT_GOVERNANCE.md"
	dgcsRegistry = "config/project-event-registry.json"
	dgcsRoot     = "AGENTS.md"
	dgcsCodex    = ".codex/AGENTS.md"
	dgcsPred     = "config/post-event181-modset-completeness-audit-selection-trusted-durable-pass-invalidation-blockade-v1-validation-receipt.json"
	dgcsPredHash = "C28E0A35491DB7711042BB41FFEF7448E53678AA3D5508FD1CF20427F9BB8343"
	dgcsPredHead = "88f02d62b66d43cc485df4c284e823b117b60bae"
)

var dgcsContractKeys = strings.Fields("schema_version scope development_only planning_only read_only consumes_event_identity canonical_gap_register_issue gap_item status latest_predecessor_resolution machine_registry_path governance_document_path root_guidance_path codex_guidance_path windows_race_qualification phase_b_real_local_evidence duplicate_key_rejection_required strict_unknown_field_rejection_required exact_contract_top_level_fields_required exact_receipt_top_level_fields_required exact_validation_lanes_required exact_safety_boundary_required exact_governance_markers_required machine_registry_mirror_regression_required full_repository_regression_required go_mod_verify_required go_vet_required utf8_secret_scan_required utf16_secret_scan_required reproducible_windows_runtime_identity_required read_only_hardware_validation_required self_hosted_codeql_sarif_required receipt_only_child_required receipt_head_revalidation_required operational_capacity_consumption_authorized game_or_mo2_access_authorized execution_authority_granted capture_authority_granted mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized predecessor_receipt_head predecessor_receipt_path predecessor_receipt_sha256 workflow_path governance_test_path implementation_paths bound_file_sha256 safety_boundary")

var dgcsReceiptKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_sha256 non_self_validating_receipt implementation_validation_completed_before_receipt_creation receipt_commit_validates_itself receipt_containing_head_requires_independent_revalidation implementation_file_sha256 validation_lanes operational_capacity_consumption_authorized game_or_mo2_access_authorized execution_authority_granted capture_authority_granted mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized safety_boundary")

var dgcsLaneKeys = strings.Fields("canonical_formatting clean_tree codeql_sarif development_governance_doc_drift_regression duplicate_key_rejection event182_authorized exact_contract_top_level_fields exact_governance_markers exact_head_checkout exact_receipt_top_level_fields exact_safety_boundary exact_validation_lanes full_repository_regression_without_receipt_test_skips game_or_mo2_access_authorized go_mod_verify go_vet legacy_3000_5000_scale_continuity machine_registry_mirror_regression operational_capacity_consumption_authorized predecessor_receipt_continuity production_merge_authorized public_release_authorized read_only_hardware_validation reproducible_windows_runtime_identity runtime_execution_capture_or_mutation_authority_granted scheme_b_isolation source_promotion_authorized strict_unknown_field_rejection utf16_secret_scan utf8_secret_scan windows_race windows_race_pass_claimed windows_race_tests_executed")

func TestPostEvent181DevelopmentGovernanceClosureSyncV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := dgcsTopology(t, root)

	contract, err := strictRepairObject(event176GitFileBytes(t, root, bindingRef, dgcsContract), dgcsContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-development-governance-closure-sync-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_DEVELOPMENT_GOVERNANCE_CLOSURE_SYNC_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "DEVELOPMENT_SOURCE_OF_TRUTH_CLOSURE" ||
		strictRepairString(contract, "status") != "GOVERNANCE_CLOSURE_SYNC_VALIDATION_REQUIRED" ||
		strictRepairString(contract, "latest_predecessor_resolution") != "LATEST_INDEPENDENTLY_REVALIDATED_NON_SELF_VALIDATING_RECEIPT" ||
		strictRepairString(contract, "windows_race_qualification") != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" ||
		strictRepairString(contract, "phase_b_real_local_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" {
		t.Fatal("governance closure identity or external-gate truth drifted")
	}
	for _, key := range []string{
		"duplicate_key_rejection_required", "strict_unknown_field_rejection_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required", "exact_governance_markers_required",
		"machine_registry_mirror_regression_required", "full_repository_regression_required", "go_mod_verify_required",
		"go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("required control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	if strictRepairString(contract, "machine_registry_path") != dgcsRegistry ||
		strictRepairString(contract, "governance_document_path") != dgcsDoc ||
		strictRepairString(contract, "root_guidance_path") != dgcsRoot ||
		strictRepairString(contract, "codex_guidance_path") != dgcsCodex ||
		strictRepairString(contract, "predecessor_receipt_head") != dgcsPredHead ||
		strictRepairString(contract, "predecessor_receipt_path") != dgcsPred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != dgcsPredHash ||
		strictRepairString(contract, "workflow_path") != dgcsWorkflow ||
		strictRepairString(contract, "governance_test_path") != dgcsTest {
		t.Fatal("governance path or predecessor binding drifted")
	}
	if dgcsSHA256(event176CapabilityReadFile(t, root, dgcsPred)) != dgcsPredHash {
		t.Fatal("predecessor receipt bytes drifted")
	}
	wantImplementation := []string{dgcsContract, dgcsDoc, dgcsTest}
	if got := dgcsStrings(t, contract["implementation_paths"]); !dgcsSameStrings(got, wantImplementation) {
		t.Fatalf("implementation paths = %v", got)
	}

	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{dgcsCodex, dgcsDoc, dgcsRegistry, dgcsRoot, dgcsTest, dgcsWorkflow}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || dgcsSHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound source-of-truth file drifted: %s", path)
		}
	}

	doc := string(event176GitFileBytes(t, root, bindingRef, dgcsDoc))
	for _, marker := range []string{
		"## Post-Event181 development closure state",
		"The latest accepted development predecessor is resolved dynamically from canonical private evidence.",
		"Phase G to Phase H non-overlap determination have independently revalidated",
		"replacement-set/feature ontology, typed evidence trust/freshness, scene-residency and bounded-solver evidence",
		"durable-PASS invalidation, and mod-set completeness audits",
		"Phase B real local Creation Kit/Papyrus capability evidence remains `OUTSTANDING_NOT_SUBSTITUTED`",
		"Windows race remains `BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN`",
		"Permanent branch/ruleset protection remains a repository-administration action outside development receipt authority.",
		"Event182 remains unallocated and unauthorized.",
		"No event allocation or runtime checkpoint follows automatically from this document.",
	} {
		if !strings.Contains(doc, marker) {
			t.Fatalf("required governance marker missing: %s", marker)
		}
	}
	for _, stale := range []string{
		"The next development checkpoint after this dedicated canonical post-allocation governance sync",
		"Until then, Event181 Phase G model implementation eligibility remains fail closed.",
		"Outstanding tracks include Windows race qualification",
		"Windows race evidence remains `DEFERRED_NO_GCC`",
	} {
		if strings.Contains(doc, stale) {
			t.Fatalf("stale governance marker remains: %s", stale)
		}
	}
	if !strings.Contains(string(event176GitFileBytes(t, root, bindingRef, dgcsRegistry)), `"next_unallocated_event": 182`) {
		t.Fatal("machine registry no longer preserves Event182 as next unallocated")
	}

	if receiptHead == "" {
		return
	}
	receipt, err := strictRepairObject(event176GitFileBytes(t, root, receiptHead, dgcsReceipt), dgcsReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-development-governance-closure-sync-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || strictRepairBool(receipt, "consumes_event_identity") ||
		strictRepairString(receipt, "predecessor_receipt_head") != dgcsPredHead ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != dgcsPredHash ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("receipt identity or chronology drifted")
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, wantImplementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantImplementation {
		if dgcsSHA256(event176GitFileBytes(t, root, bindingRef, path)) != strictRepairString(files, path) {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, dgcsLaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range dgcsLaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized",
			"production_merge_authorized", "public_release_authorized",
			"runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized",
			"windows_race_pass_claimed", "windows_race_tests_executed":
			if strictRepairBool(lanes, key) {
				t.Fatalf("receipt lane widened: %s", key)
			}
		case "windows_race":
			if strictRepairString(lanes, key) != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" {
				t.Fatal("receipt race truth drifted")
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181DevelopmentGovernanceClosureSyncV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, dgcsContract)
	for label, malformed := range map[string][]byte{
		"duplicate": []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown":   []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"missing":   []byte(strings.Replace(string(raw), `"scope"`, `"scope_removed"`, 1)),
	} {
		if _, err := strictRepairObject(malformed, dgcsContractKeys); err == nil {
			t.Fatalf("%s contract was admitted", label)
		}
	}
	if _, _, receiptHead := dgcsTopology(t, root); receiptHead != "" {
		raw = event176CapabilityReadFile(t, root, dgcsReceipt)
		for label, malformed := range map[string][]byte{
			"duplicate": []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
			"unknown":   []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
			"missing":   []byte(strings.Replace(string(raw), `"scope"`, `"scope_removed"`, 1)),
		} {
			if _, err := strictRepairObject(malformed, dgcsReceiptKeys); err == nil {
				t.Fatalf("%s receipt was admitted", label)
			}
		}
	}
}

func dgcsTopology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", dgcsWorkflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("workflow introduction count = %d", len(workflowTouch))
	}
	routing = workflowTouch[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != dgcsPredHead {
		t.Fatal("routing is not a direct accepted predecessor-receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", dgcsPredHead, routing)); len(delta) != 1 || delta[0] != dgcsWorkflow {
		t.Fatalf("routing delta = %v", delta)
	}
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", dgcsPredHead))
	if len(predParents) != 2 {
		t.Fatal("predecessor receipt must have one parent")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predParents[1], dgcsPredHead)); len(delta) != 1 || delta[0] != dgcsPred {
		t.Fatal("predecessor is not receipt-only")
	}

	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", dgcsReceipt))
	if len(receiptTouch) > 1 {
		t.Fatal("receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		hp := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(hp) != 2 {
			t.Fatal("receipt must have one parent")
		}
		bindingRef = hp[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != dgcsReceipt {
			t.Fatal("receipt head is not receipt-only")
		}
	}
	ip := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(ip) != 2 || ip[1] != routing {
		t.Fatal("implementation is not a direct routing child")
	}
	got := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	want := []string{dgcsContract, dgcsDoc, dgcsTest}
	if !dgcsSameStrings(got, want) {
		t.Fatalf("implementation delta = %v", got)
	}
	return routing, bindingRef, receiptHead
}

func dgcsStrings(t *testing.T, value any) []string {
	t.Helper()
	items, ok := value.([]any)
	if !ok {
		t.Fatal("value is not an array")
	}
	out := make([]string, len(items))
	for i, item := range items {
		var ok bool
		out[i], ok = item.(string)
		if !ok {
			t.Fatal("array contains non-string")
		}
	}
	return out
}

func dgcsSameStrings(a, b []string) bool {
	a = append([]string(nil), a...)
	b = append([]string(nil), b...)
	sort.Strings(a)
	sort.Strings(b)
	return reflectStringsEqual(a, b)
}

func dgcsSHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
