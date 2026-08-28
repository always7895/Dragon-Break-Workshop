package retentionplan

import (
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent171RuntimeOperationalExecutionPolicyDecisionContract(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	contractPath := "config/event171-runtime-operational-execution-policy-decision-contract.json"
	receiptPath := "config/event171-runtime-operational-execution-policy-decision-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(contractPath)))
	if err != nil {
		t.Fatalf("read Event171 contract: %v", err)
	}
	if err := preflightEvent169ReceiptJSON(raw); err != nil {
		t.Fatalf("reject duplicate Event171 contract keys: %v", err)
	}
	var rawContract map[string]json.RawMessage
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	if err := decoder.Decode(&rawContract); err != nil {
		t.Fatalf("decode Event171 contract: %v", err)
	}
	if err := requireJSONEOF(decoder); err != nil {
		t.Fatalf("Event171 contract trailing data: %v", err)
	}
	expectedContractKeys := []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included",
		"canonical_allocation_receipt_sha", "canonical_allocation_receipt_tree_sha", "canonical_allocation_receipt_parent_sha", "canonical_allocation_routing_sha",
		"canonical_allocation_receipt_path", "canonical_allocation_receipt_blob_sha", "canonical_allocation_receipt_bytes", "canonical_allocation_receipt_sha256",
		"routing_base_head", "workflow_tree_sha", "workflow_git_blob_sha",
		"validated_event171_machine_allocation_required", "validated_event170_review_receipt_required", "exact_event170_review_semantic_binding_required",
		"decision_must_remain_inside_reviewed_event169_request_window", "upstream_authorization_freshness_may_be_extended",
		"standing_event90_development_only_policy_applied", "policy_change_granted_for_future_gate_eligibility_by_decision",
		"future_runtime_operational_execution_gate_eligibility_approved", "fresh_runtime_use_authorization_still_required",
		"independent_runtime_use_authorization_review_still_required", "separate_runtime_operational_execution_gate_required",
		"runtime_operational_execution_authorized_by_gate", "runtime_operational_execution_performed_by_gate", "operational_capacity_consumption_authorized_by_gate",
		"capacity_usable_for_installation", "runtime_capacity_claim_authorized", "production_capacity_authorized", "filesystem_observation_authorized_by_gate",
		"filesystem_mutation_authorized_by_gate", "runtime_action_authorized_by_gate", "deletion_authorized_by_gate", "scheme_b_routing_isolation_required",
		"routing_head_workflow_tree_equality_required", "validation_head_routing_base_ancestry_required", "isolated_event171_delta_required",
		"automatic_push_prohibited", "automatic_schedule_prohibited", "automatic_pull_request_target_prohibited", "validation_receipt_path",
		"validation_receipt_required_only_after_implementation_validation", "non_self_validating_receipt_required",
		"receipt_containing_head_requires_independent_revalidation", "required_package", "required_tests", "bound_files", "public_release_boundary", "safety_boundary",
	}
	if !exactJSONKeys(rawContract, expectedContractKeys) {
		t.Fatal("Event171 contract top-level schema is not exact")
	}
	var contract map[string]any
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event171 contract values: %v", err)
	}
	str := func(key string) string {
		v, ok := contract[key].(string)
		if !ok {
			t.Fatalf("Event171 contract field %s is not a string", key)
		}
		return v
	}
	boolean := func(key string) bool {
		v, ok := contract[key].(bool)
		if !ok {
			t.Fatalf("Event171 contract field %s is not a bool", key)
		}
		return v
	}
	number := func(key string) int {
		v, ok := contract[key].(float64)
		if !ok || v != float64(int(v)) {
			t.Fatalf("Event171 contract field %s is not an integer", key)
		}
		return int(v)
	}
	if str("schema_version") != "modops.event171-runtime-operational-execution-policy-decision-contract.v1" || number("event") != 171 || number("parent_event") != 170 || str("scope") != "DEVELOPMENT_ONLY_RUNTIME_OPERATIONAL_EXECUTION_POLICY_DECISION" {
		t.Fatal("unexpected Event171 contract identity")
	}
	for _, key := range []string{
		"development_only",
		"planning_only",
		"validated_event171_machine_allocation_required",
		"validated_event170_review_receipt_required",
		"exact_event170_review_semantic_binding_required",
		"decision_must_remain_inside_reviewed_event169_request_window",
		"standing_event90_development_only_policy_applied",
		"policy_change_granted_for_future_gate_eligibility_by_decision",
		"future_runtime_operational_execution_gate_eligibility_approved",
		"fresh_runtime_use_authorization_still_required",
		"independent_runtime_use_authorization_review_still_required",
		"separate_runtime_operational_execution_gate_required",
		"scheme_b_routing_isolation_required",
		"routing_head_workflow_tree_equality_required",
		"validation_head_routing_base_ancestry_required",
		"isolated_event171_delta_required",
		"automatic_push_prohibited",
		"automatic_schedule_prohibited",
		"automatic_pull_request_target_prohibited",
		"validation_receipt_required_only_after_implementation_validation",
		"non_self_validating_receipt_required",
		"receipt_containing_head_requires_independent_revalidation",
	} {
		if !boolean(key) {
			t.Fatalf("Event171 contract is missing required closed-gate flag %s", key)
		}
	}
	for _, key := range []string{
		"production_scope_included",
		"upstream_authorization_freshness_may_be_extended",
		"runtime_operational_execution_authorized_by_gate",
		"runtime_operational_execution_performed_by_gate",
		"operational_capacity_consumption_authorized_by_gate",
		"capacity_usable_for_installation",
		"runtime_capacity_claim_authorized",
		"production_capacity_authorized",
		"filesystem_observation_authorized_by_gate",
		"filesystem_mutation_authorized_by_gate",
		"runtime_action_authorized_by_gate",
		"deletion_authorized_by_gate",
	} {
		if boolean(key) {
			t.Fatalf("Event171 contract widens runtime authority through %s", key)
		}
	}
	if str("validation_receipt_path") != receiptPath || str("required_package") != "./internal/retentionplan" {
		t.Fatal("Event171 validation path drifted")
	}
	requiredTestsRaw, ok := contract["required_tests"].([]any)
	if !ok || len(requiredTestsRaw) != 5 {
		t.Fatal("Event171 required-test coverage mismatch")
	}
	requiredTests := map[string]bool{
		"TestBuildRuntimeOperationalExecutionPolicyDecisionApprovesOnlyFutureGateEligibility":   true,
		"TestBuildRuntimeOperationalExecutionPolicyDecisionRejectsDriftedOrWidenedReview":       true,
		"TestBuildRuntimeOperationalExecutionPolicyDecisionRejectsUnknownFieldsAndClosedWindow": true,
		"TestEvent171RuntimeOperationalExecutionPolicyDecisionContract":                         true,
		"TestEvent171RuntimeOperationalExecutionPolicyDecisionOptionalReceiptStructure":         true,
	}
	for _, item := range requiredTestsRaw {
		name, ok := item.(string)
		if !ok || !requiredTests[name] {
			t.Fatalf("Event171 unexpected required test %v", item)
		}
		delete(requiredTests, name)
	}
	if len(requiredTests) != 0 {
		t.Fatal("Event171 required-test coverage is incomplete")
	}

	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	git := func(args ...string) string {
		out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("git %s: %v\n%s", strings.Join(args, " "), err, out)
		}
		return strings.TrimSpace(string(out))
	}
	const allocationReceipt = "fdbdc5aec0b72fa16c29b7b2115a1c02e1e8e65d"
	const allocationTree = "024a088eb0b2dbd211150c355cae5151b746a721"
	const allocationImplementation = "e06539328cd6609989913be61be69c98aa9cafd5"
	const allocationRouting = "d9534fad5297dd1d33c454318fbad71d132d8ac7"
	const allocationReceiptPath = "config/event171-policy-decision-allocation-v1-validation-receipt.json"
	const allocationReceiptBlob = "024261d5fe00c1da511dc035e6248bcd470677cd"
	const allocationReceiptSHA256 = "055adbb1cac8e8eb9eaa8c5d2c45e1681c244d1d2f33122db87e24b7df68c1a2"
	const routingHead = "6de4fdd0e39e31ef7e5906b0e1d0652a9dc58765"
	const workflowTree = "5a3abe9191725b7b16902dc36afabfef43537e21"
	const workflowBlob = "b91a7119092c1ea2460a651920442ff570b1fec9"
	if str("canonical_allocation_receipt_sha") != allocationReceipt || str("canonical_allocation_receipt_tree_sha") != allocationTree ||
		str("canonical_allocation_receipt_parent_sha") != allocationImplementation || str("canonical_allocation_routing_sha") != allocationRouting ||
		str("canonical_allocation_receipt_path") != allocationReceiptPath || str("canonical_allocation_receipt_blob_sha") != allocationReceiptBlob ||
		number("canonical_allocation_receipt_bytes") != 5111 || str("canonical_allocation_receipt_sha256") != allocationReceiptSHA256 ||
		str("routing_base_head") != routingHead || str("workflow_tree_sha") != workflowTree || str("workflow_git_blob_sha") != workflowBlob {
		t.Fatal("Event171 exact allocation or routing binding drifted")
	}
	if git("rev-parse", allocationReceipt+"^{tree}") != allocationTree || git("rev-parse", allocationReceipt+"^") != allocationImplementation ||
		git("rev-parse", allocationImplementation+"^") != allocationRouting || git("rev-parse", routingHead+"^") != allocationReceipt ||
		git("rev-parse", allocationReceipt+":"+allocationReceiptPath) != allocationReceiptBlob ||
		git("rev-parse", routingHead+":.github/workflows") != workflowTree ||
		git("rev-parse", routingHead+":.github/workflows/pr-event171-runtime-operational-execution-policy-decision-self-hosted-validation.yml") != workflowBlob {
		t.Fatal("Event171 allocation/routing commit, tree, parent, or blob proof failed")
	}
	routingChanged := strings.Fields(git("diff-tree", "--no-commit-id", "--name-only", "-r", allocationReceipt, routingHead))
	if len(routingChanged) != 1 || routingChanged[0] != ".github/workflows/pr-event171-runtime-operational-execution-policy-decision-self-hosted-validation.yml" {
		t.Fatal("Event171 routing commit is not workflow-only")
	}
	allocationRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(allocationReceiptPath)))
	if err != nil {
		t.Fatalf("read canonical allocation receipt bytes: %v", err)
	}
	allocationSum := sha256.Sum256(allocationRaw)
	if len(allocationRaw) != 5111 || fmt.Sprintf("%x", allocationSum) != allocationReceiptSHA256 {
		t.Fatal("Event171 canonical allocation receipt byte binding failed")
	}
	validationRef := "HEAD"
	receiptRaw, receiptErr := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptPath)))
	if receiptErr == nil {
		var receipt struct {
			ImplementationHead string `json:"implementation_validation_head"`
		}
		if err := json.Unmarshal(receiptRaw, &receipt); err != nil || !sha40.MatchString(receipt.ImplementationHead) {
			t.Fatal("Event171 receipt implementation identity is invalid")
		}
		touching := strings.Fields(git("log", "--format=%H", "--", receiptPath))
		if len(touching) != 1 {
			t.Fatal("Event171 receipt must have one immutable introduction")
		}
		git("merge-base", "--is-ancestor", touching[0], "HEAD")
		validationRef = receipt.ImplementationHead
	} else if !errors.Is(receiptErr, os.ErrNotExist) {
		t.Fatalf("read Event171 receipt: %v", receiptErr)
	}

	bound, ok := contract["bound_files"].(map[string]any)
	if !ok || len(bound) != 16 {
		t.Fatal("Event171 contract bound-file coverage mismatch")
	}
	for relative, value := range bound {
		entry, ok := value.(map[string]any)
		if !ok {
			t.Fatalf("Event171 bound file %s is malformed", relative)
		}
		blob, ok := entry["git_blob_sha"].(string)
		clean := filepath.ToSlash(relative)
		if !ok || relative == "" || relative != clean || filepath.IsAbs(filepath.FromSlash(clean)) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") || !sha40.MatchString(blob) {
			t.Fatalf("Event171 contract contains unsafe bound file %q", relative)
		}
		if git("rev-parse", validationRef+":"+clean) != blob {
			t.Fatalf("Event171 historical bound blob mismatch for %s", relative)
		}
	}
	public, ok := contract["public_release_boundary"].(map[string]any)
	if !ok || public["public_snapshot_authorized"] != false || public["clean_export_without_inherited_git_history_required_before_future_public_snapshot"] != true || public["required_privacy_check"] != "scripts/check_public_privacy.py" || public["privacy_or_secret_finding_fails_closed"] != true {
		t.Fatal("Event171 public-release boundary mismatch")
	}
	safety, ok := contract["safety_boundary"].(map[string]any)
	if !ok {
		t.Fatal("Event171 safety boundary is malformed")
	}
	for name, value := range safety {
		opened, ok := value.(bool)
		if !ok || opened {
			t.Fatalf("Event171 contract opens safety boundary %s", name)
		}
	}
}

func TestEvent171RuntimeOperationalExecutionPolicyDecisionPolicyAndCheckpointAreExact(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	cases := []struct {
		path string
		keys []string
	}{
		{
			path: "config/event171-runtime-operational-execution-policy-decision-policy.json",
			keys: []string{"schema_version", "event", "parent_event", "scope", "standing_event90_development_only_policy_applied", "decision_outcome", "exact_event170_review_binding_required", "decision_must_remain_inside_reviewed_event169_request_window", "upstream_authorization_freshness_may_be_extended", "policy_change_granted_for_future_gate_eligibility", "future_runtime_operational_execution_gate_eligibility_approved", "fresh_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_still_required", "separate_runtime_operational_execution_gate_required", "runtime_operational_execution_authorized_by_this_gate", "runtime_operational_execution_performed_by_this_gate", "operational_capacity_consumption_authorized_by_this_gate", "installation_authorized", "runtime_action_authorized", "filesystem_observation_authorized", "filesystem_mutation_authorized", "deletion_authorized", "production_scope_included", "cloud_automatic_invocation", "public_snapshot_authorized"},
		},
		{
			path: "validation/checkpoints/event171-runtime-operational-execution-policy-decision-v1.json",
			keys: []string{"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included", "decision_outcome", "exact_event170_review_binding_required", "decision_must_remain_inside_reviewed_event169_request_window", "policy_change_granted_for_future_gate_eligibility", "future_runtime_operational_execution_gate_eligibility_approved", "runtime_operational_execution_authorized", "runtime_operational_execution_performed", "operational_capacity_consumed", "fresh_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_still_required", "separate_runtime_operational_execution_gate_required", "filesystem_observation_authorized", "filesystem_mutation_authorized", "installation_authorized", "mod_activation_authorized", "automatic_mod_deletion_authorized", "loot_or_load_order_apply_authorized", "formal_profile_write_authorized", "cloud_automatic_invocation_authorized", "public_snapshot_authorized"},
		},
	}
	for _, tc := range cases {
		raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(tc.path)))
		if err != nil {
			t.Fatalf("read %s: %v", tc.path, err)
		}
		if err := preflightEvent169ReceiptJSON(raw); err != nil {
			t.Fatalf("duplicate key in %s: %v", tc.path, err)
		}
		var object map[string]json.RawMessage
		decoder := json.NewDecoder(strings.NewReader(string(raw)))
		if err := decoder.Decode(&object); err != nil {
			t.Fatalf("decode %s: %v", tc.path, err)
		}
		if err := requireJSONEOF(decoder); err != nil || !exactJSONKeys(object, tc.keys) {
			t.Fatalf("%s does not have the exact fail-closed schema", tc.path)
		}
	}
}
