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
	postEvent181BranchRetentionV2Contract = "config/post-event181-branch-evidence-retention-governance-v2-contract.json"
	postEvent181BranchRetentionV2Receipt  = "config/post-event181-branch-evidence-retention-governance-v2-validation-receipt.json"
	postEvent181BranchRetentionV2Workflow = ".github/workflows/pr-post-event181-branch-evidence-retention-governance-v2-self-hosted-validation.yml"
	postEvent181BranchRetentionV2Source   = "internal/branchretention/model.go"
	postEvent181BranchRetentionV2UnitTest = "internal/branchretention/model_test.go"
	postEvent181BranchRetentionV2GovTest  = "internal/projectgovernance/post_event181_branch_evidence_retention_governance_v2_test.go"
	postEvent181BranchRetentionV2Pred     = "config/event181-phase-g-to-phase-h-non-overlap-determination-v2-validation-receipt.json"
	postEvent181BranchRetentionV2PredHash = "045241674795839570DA510CD5F96AA347E392153BD731271F3B5AFDB310B45E"
	postEvent181BranchRetentionV2PredSpec = "config/event181-phase-g-to-phase-h-non-overlap-determination-v2-contract.json"
	postEvent181BranchRetentionV2SpecHash = "0C91C01E4A510185CE980E8F4F6F634B24D69C34EF31F42174FED4EC83A6452A"
	postEvent181BranchRetentionV2PredWF   = ".github/workflows/pr-event181-phase-g-to-phase-h-non-overlap-source-truth-v2-self-hosted-validation.yml"
	postEvent181BranchRetentionV2Scope    = "DEVELOPMENT_ONLY_POST_EVENT181_BRANCH_EVIDENCE_RETENTION_GOVERNANCE_V2"
)

var postEvent181BranchRetentionV2ContractKeys = []string{
	"ancestry_revalidation_required", "bound_file_sha256", "branch_deletion_authorized",
	"branch_deletion_candidate_is_not_authorization", "branch_deletion_executed", "canonical_gap_register_issue",
	"canonical_input_order_required", "capture_authority_granted", "classification_categories",
	"classification_precedence", "consumes_event_identity", "destructive_authorization_must_be_separate",
	"development_only", "direct_implementation_child_of_routing_required", "duplicate_key_rejection_required",
	"event182_authorized", "exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
	"exact_ref_revalidation_required", "exact_safety_boundary_required", "exact_validation_lanes_required",
	"execution_authority_granted", "filesystem_mutation_authorized", "full_repository_regression_required",
	"game_or_mo2_access_authorized", "gap_item", "go_mod_verify_required", "go_vet_required",
	"governance_test_path", "historical_predecessor_receipt_bytes_immutable_required",
	"mutation_authority_granted", "operational_capacity_consumption_authorized", "planning_only",
	"predecessor_contract_path", "predecessor_contract_sha256", "predecessor_receipt_path",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "read_only", "read_only_hardware_validation_required", "receipt_binding",
	"receipt_dependency_revalidation_required", "receipt_only_child_required", "required_ref_evidence_fields",
	"reproducible_windows_runtime_identity_required", "safety_boundary", "schema_version", "scope",
	"self_hosted_codeql_sarif_required", "source_path", "source_promotion_authorized",
	"strict_unknown_field_rejection_required", "unit_test_path", "utf16_secret_scan_required",
	"utf8_secret_scan_required", "workflow_path", "workflow_tree_equality_required",
}

var postEvent181BranchRetentionV2ReceiptKeys = []string{
	"branch_deletion_authorized", "branch_deletion_executed", "capture_authority_granted", "consumes_event_identity",
	"development_only", "event182_authorized", "execution_authority_granted", "game_or_mo2_access_authorized",
	"implementation_file_sha256", "implementation_validation_completed_before_receipt_creation",
	"mutation_authority_granted", "non_self_validating_receipt", "operational_capacity_consumption_authorized",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version",
	"scope", "source_promotion_authorized", "status", "validation_lanes",
}

var postEvent181BranchRetentionV2LaneKeys = []string{
	"branch_deletion_authorized", "branch_deletion_executed", "branch_evidence_retention_governance_v2",
	"canonical_formatting", "duplicate_key_rejection", "event182_authorized", "exact_contract_top_level_fields",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized", "go_mod_verify",
	"go_vet", "legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"phase_b_real_local_capability_evidence", "phase_e_runtime_evidence", "phase_f_runtime_evidence",
	"phase_g_model_scope", "phase_g_runtime_evidence", "phase_h_runtime_evidence", "predecessor_actions_chronology",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized",
	"read_only_hardware_validation", "reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted", "scheme_b_isolation", "self_hosted_codeql_sarif",
	"source_promotion_authorized", "strict_unknown_field_rejection", "utf16_secret_scan", "utf8_secret_scan",
	"windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

var postEvent181BranchRetentionV2PredReceiptKeys = []string{
	"schema_version", "event", "successor_event", "scope", "development_only", "determination_only",
	"status", "non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"event182_authorized", "implementation_file_sha256", "validation_lanes", "public_release_boundary", "safety_boundary",
}

var postEvent181BranchRetentionV2PredLaneKeys = []string{
	"exact_head_checkout", "scheme_b_isolation", "predecessor_topology", "predecessor_actions_chronology",
	"direct_implementation_topology", "canonical_formatting", "go_mod_verify",
	"full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan",
	"phase_g_to_phase_h_non_overlap_determination_v2", "legacy_3000_5000_scale_continuity", "go_vet",
	"reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	"phase_b_real_local_capability_evidence", "phase_g_runtime_evidence", "phase_g_model_scope",
	"phase_h_runtime_evidence", "runtime_launch_capture_write_or_input_authority_granted",
	"windows_race", "windows_race_tests_executed", "windows_race_pass_claimed", "event182_authorized",
}

func TestPostEvent181BranchEvidenceRetentionGovernanceV2ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, postEvent181BranchRetentionV2Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := postEvent181BranchRetentionV2StrictObject(t, raw, postEvent181BranchRetentionV2ContractKeys)

	if event176NonOverlapString(t, m, "schema_version") != "modops.post-event181-branch-evidence-retention-governance-contract.v2" ||
		event176NonOverlapString(t, m, "scope") != postEvent181BranchRetentionV2Scope ||
		!event176NonOverlapBool(t, m, "development_only") || !event176NonOverlapBool(t, m, "planning_only") ||
		!event176NonOverlapBool(t, m, "read_only") || event176NonOverlapBool(t, m, "consumes_event_identity") ||
		event176NonOverlapInt(t, m, "canonical_gap_register_issue") != 120 ||
		event176NonOverlapString(t, m, "gap_item") != "BRANCH_RETENTION_AND_CLEANUP_CONTRACT" {
		t.Fatal("post-Event181 branch-retention V2 identity drifted")
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "filesystem_mutation_authorized",
		"branch_deletion_authorized", "branch_deletion_executed", "source_promotion_authorized", "production_merge_authorized",
		"public_release_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized",
	} {
		if event176NonOverlapBool(t, m, key) {
			t.Fatalf("post-Event181 branch-retention V2 widened authority: %s", key)
		}
	}
	for _, key := range []string{
		"ancestry_revalidation_required", "branch_deletion_candidate_is_not_authorization", "canonical_input_order_required",
		"destructive_authorization_must_be_separate", "direct_implementation_child_of_routing_required",
		"duplicate_key_rejection_required", "exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required", "exact_ref_revalidation_required", "exact_safety_boundary_required",
		"exact_validation_lanes_required", "full_repository_regression_required", "go_mod_verify_required",
		"go_vet_required", "historical_predecessor_receipt_bytes_immutable_required",
		"read_only_hardware_validation_required", "receipt_dependency_revalidation_required", "receipt_only_child_required",
		"reproducible_windows_runtime_identity_required", "self_hosted_codeql_sarif_required",
		"strict_unknown_field_rejection_required", "utf16_secret_scan_required", "utf8_secret_scan_required",
		"workflow_tree_equality_required",
	} {
		if !event176NonOverlapBool(t, m, key) {
			t.Fatalf("post-Event181 branch-retention V2 invariant disabled: %s", key)
		}
	}
	wantCategories := []string{"PROTECTED_EVIDENCE", "ACTIVE_DEPENDENCY", "SUPERSEDED_REPAIR", "DELETION_CANDIDATE"}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "classification_categories"), wantCategories) ||
		!reflect.DeepEqual(event176NonOverlapStrings(t, m, "classification_precedence"), wantCategories) {
		t.Fatal("post-Event181 branch-retention V2 classification precedence drifted")
	}
	if event176NonOverlapString(t, m, "predecessor_receipt_path") != postEvent181BranchRetentionV2Pred ||
		event176NonOverlapString(t, m, "predecessor_receipt_sha256") != postEvent181BranchRetentionV2PredHash ||
		event176NonOverlapString(t, m, "predecessor_contract_path") != postEvent181BranchRetentionV2PredSpec ||
		event176NonOverlapString(t, m, "predecessor_contract_sha256") != postEvent181BranchRetentionV2SpecHash ||
		event176CapabilitySHA256(event176CapabilityReadFile(t, root, postEvent181BranchRetentionV2Pred)) != postEvent181BranchRetentionV2PredHash ||
		event176CapabilitySHA256(event176CapabilityReadFile(t, root, postEvent181BranchRetentionV2PredSpec)) != postEvent181BranchRetentionV2SpecHash {
		t.Fatal("post-Event181 branch-retention V2 predecessor binding drifted")
	}
	if event176NonOverlapString(t, m, "workflow_path") != postEvent181BranchRetentionV2Workflow ||
		event176NonOverlapString(t, m, "source_path") != postEvent181BranchRetentionV2Source ||
		event176NonOverlapString(t, m, "unit_test_path") != postEvent181BranchRetentionV2UnitTest ||
		event176NonOverlapString(t, m, "governance_test_path") != postEvent181BranchRetentionV2GovTest {
		t.Fatal("post-Event181 branch-retention V2 path binding drifted")
	}
	assertStrictRepairClosed(t, strictRepairMap(m, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(m, "public_release_boundary"))

	predRaw := event176CapabilityReadFile(t, root, postEvent181BranchRetentionV2Pred)
	pred := postEvent181BranchRetentionV2StrictObject(t, predRaw, postEvent181BranchRetentionV2PredReceiptKeys)
	if event176NonOverlapString(t, pred, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, pred, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, pred, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, pred, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, pred, "receipt_containing_head_requires_independent_revalidation") ||
		event176NonOverlapBool(t, pred, "event182_authorized") {
		t.Fatal("latest Phase G-to-H receipt sequencing drifted")
	}
	predLanes := strictRepairMap(pred, "validation_lanes")
	if err := strictRepairExactKeys(predLanes, postEvent181BranchRetentionV2PredLaneKeys); err != nil {
		t.Fatal(err)
	}
	if event176NonOverlapString(t, predLanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, predLanes, "phase_g_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, predLanes, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapString(t, predLanes, "phase_h_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapBool(t, predLanes, "runtime_launch_capture_write_or_input_authority_granted") ||
		event176NonOverlapBool(t, predLanes, "event182_authorized") {
		t.Fatal("latest Phase G-to-H runtime boundary drifted")
	}
	predSafety := strictRepairMap(pred, "safety_boundary")
	predSafetyKeys := []string{
		"automatic_mod_deletion_authorized", "cloud_automatic_invocation_authorized", "filesystem_mutation_authorized",
		"formal_profile_write_authorized", "game_or_mo2_execution_authorized", "installation_authorized",
		"loot_or_load_order_apply_authorized", "mod_activation_authorized", "production_merge_authorized",
		"public_release_authorized", "runtime_action_authorized", "runtime_operational_execution_authorized",
		"source_promotion_authorized",
	}
	if err := strictRepairExactKeys(predSafety, predSafetyKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range predSafetyKeys {
		if event176NonOverlapBool(t, predSafety, key) {
			t.Fatalf("latest Phase G-to-H predecessor widened safety authority: %s", key)
		}
	}
	assertStrictRepairPublic(t, strictRepairMap(pred, "public_release_boundary"))

	predTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", postEvent181BranchRetentionV2Pred))
	predWFTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", postEvent181BranchRetentionV2PredWF))
	wfTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", postEvent181BranchRetentionV2Workflow))
	if len(predTouch) != 1 || len(predWFTouch) != 1 || len(wfTouch) != 1 {
		t.Fatal("post-Event181 branch-retention V2 predecessor/workflow introduction is not unique")
	}
	predCommit := predTouch[0]
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", predCommit))
	if len(predParents) != 2 {
		t.Fatal("latest Phase G-to-H receipt is not single-parent")
	}
	predImpl := predParents[1]
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predImpl, predCommit)); len(delta) != 1 || delta[0] != postEvent181BranchRetentionV2Pred {
		t.Fatalf("latest Phase G-to-H receipt is not receipt-only: %v", delta)
	}
	predRouting := predWFTouch[0]
	predImplParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", predImpl))
	if len(predImplParents) != 2 || predImplParents[1] != predRouting {
		t.Fatal("latest Phase G-to-H implementation topology drifted")
	}

	routing := wfTouch[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predCommit {
		t.Fatal("post-Event181 branch-retention V2 routing is not direct latest receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predCommit, routing)); len(delta) != 1 || delta[0] != postEvent181BranchRetentionV2Workflow {
		t.Fatalf("post-Event181 branch-retention V2 routing is not workflow-only: %v", delta)
	}

	bindingRef := "HEAD"
	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", postEvent181BranchRetentionV2Receipt))
	if len(receiptTouch) > 1 {
		t.Fatal("post-Event181 branch-retention V2 receipt introduction is not unique")
	}
	if len(receiptTouch) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptTouch[0]))
		if len(parents) != 2 {
			t.Fatal("post-Event181 branch-retention V2 receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptTouch[0])); len(delta) != 1 || delta[0] != postEvent181BranchRetentionV2Receipt {
			t.Fatalf("post-Event181 branch-retention V2 receipt is not receipt-only: %v", delta)
		}
	}
	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("post-Event181 branch-retention V2 implementation is not one direct routing child")
	}
	wantDelta := []string{postEvent181BranchRetentionV2Contract, postEvent181BranchRetentionV2Source, postEvent181BranchRetentionV2UnitTest, postEvent181BranchRetentionV2GovTest}
	gotDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(wantDelta)
	sort.Strings(gotDelta)
	if !reflect.DeepEqual(gotDelta, wantDelta) {
		t.Fatalf("post-Event181 branch-retention V2 implementation delta = %v, want %v", gotDelta, wantDelta)
	}
	workflowTree := gitOutput(t, root, "rev-parse", routing+":.github/workflows")
	if gitOutput(t, root, "rev-parse", bindingRef+":.github/workflows") != workflowTree ||
		(len(receiptTouch) == 1 && gitOutput(t, root, "rev-parse", receiptTouch[0]+":.github/workflows") != workflowTree) {
		t.Fatal("post-Event181 branch-retention V2 workflow tree drifted after routing")
	}

	bound := strictRepairMap(m, "bound_file_sha256")
	wantBound := []string{postEvent181BranchRetentionV2Workflow, postEvent181BranchRetentionV2Pred, postEvent181BranchRetentionV2PredSpec, postEvent181BranchRetentionV2Source, postEvent181BranchRetentionV2UnitTest, postEvent181BranchRetentionV2GovTest}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := event176NonOverlapString(t, bound, path)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("post-Event181 branch-retention V2 byte binding mismatch: %s", path)
		}
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(postEvent181BranchRetentionV2Receipt)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	r := postEvent181BranchRetentionV2StrictObject(t, receiptRaw, postEvent181BranchRetentionV2ReceiptKeys)
	if event176NonOverlapString(t, r, "schema_version") != "modops.post-event181-branch-evidence-retention-governance-validation-receipt.v2" ||
		event176NonOverlapString(t, r, "scope") != postEvent181BranchRetentionV2Scope ||
		!event176NonOverlapBool(t, r, "development_only") || event176NonOverlapBool(t, r, "consumes_event_identity") ||
		event176NonOverlapString(t, r, "status") != "VALIDATED_GOVERNANCE_MODEL_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, r, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, r, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, r, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, r, "receipt_containing_head_requires_independent_revalidation") ||
		event176NonOverlapString(t, r, "predecessor_receipt_sha256") != postEvent181BranchRetentionV2PredHash {
		t.Fatal("post-Event181 branch-retention V2 receipt sequencing drifted")
	}
	for _, key := range []string{"branch_deletion_authorized", "branch_deletion_executed", "capture_authority_granted", "event182_authorized", "execution_authority_granted", "game_or_mo2_access_authorized", "mutation_authority_granted", "operational_capacity_consumption_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if event176NonOverlapBool(t, r, key) {
			t.Fatalf("post-Event181 branch-retention V2 receipt widened authority: %s", key)
		}
	}
	files := strictRepairMap(r, "implementation_file_sha256")
	wantFiles := []string{postEvent181BranchRetentionV2Workflow, postEvent181BranchRetentionV2Pred, postEvent181BranchRetentionV2PredSpec, postEvent181BranchRetentionV2Contract, postEvent181BranchRetentionV2Source, postEvent181BranchRetentionV2UnitTest, postEvent181BranchRetentionV2GovTest}
	if err := strictRepairExactKeys(files, wantFiles); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantFiles {
		want := event176NonOverlapString(t, files, path)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("post-Event181 branch-retention V2 receipt-parent binding mismatch: %s", path)
		}
	}
	lanes := strictRepairMap(r, "validation_lanes")
	if err := strictRepairExactKeys(lanes, postEvent181BranchRetentionV2LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{
		"branch_evidence_retention_governance_v2", "canonical_formatting", "duplicate_key_rejection",
		"exact_contract_top_level_fields", "exact_head_checkout", "exact_receipt_top_level_fields",
		"exact_safety_boundary", "exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
		"go_mod_verify", "go_vet", "legacy_3000_5000_scale_continuity", "predecessor_actions_chronology",
		"predecessor_receipt_continuity", "read_only_hardware_validation", "reproducible_windows_runtime_identity",
		"scheme_b_isolation", "self_hosted_codeql_sarif", "strict_unknown_field_rejection", "utf16_secret_scan", "utf8_secret_scan",
	} {
		if event176NonOverlapString(t, lanes, key) != "PASS" {
			t.Fatalf("post-Event181 branch-retention V2 lane %s is not PASS", key)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_f_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapString(t, lanes, "phase_h_runtime_evidence") != "RUNTIME_UNKNOWN" {
		t.Fatal("post-Event181 branch-retention V2 receipt changed runtime evidence")
	}
	for _, key := range []string{"branch_deletion_authorized", "branch_deletion_executed", "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized", "production_merge_authorized", "public_release_authorized", "runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized"} {
		if event176NonOverlapBool(t, lanes, key) {
			t.Fatalf("post-Event181 branch-retention V2 lane widened authority: %s", key)
		}
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" &&
		(event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")) {
		t.Fatal("post-Event181 branch-retention V2 deferred race lane overclaims execution")
	}
	assertStrictRepairClosed(t, strictRepairMap(r, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(r, "public_release_boundary"))
}

func TestPostEvent181BranchEvidenceRetentionGovernanceV2RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, postEvent181BranchRetentionV2Contract)
	duplicate := []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1))
	if _, err := strictRepairObject(duplicate, postEvent181BranchRetentionV2ContractKeys); err == nil {
		t.Fatal("post-Event181 branch-retention V2 accepted duplicate Contract key")
	}
	unknown := []byte(strings.Replace(string(raw), `"workflow_path":`, `"unknown_top_level":false,"workflow_path":`, 1))
	if _, err := strictRepairObject(unknown, postEvent181BranchRetentionV2ContractKeys); err == nil {
		t.Fatal("post-Event181 branch-retention V2 accepted unknown Contract field")
	}
}

func postEvent181BranchRetentionV2StrictObject(t *testing.T, raw []byte, keys []string) map[string]any {
	t.Helper()
	if _, err := strictRepairObject(raw, keys); err != nil {
		t.Fatal(err)
	}
	return event176NonOverlapObject(t, raw)
}
