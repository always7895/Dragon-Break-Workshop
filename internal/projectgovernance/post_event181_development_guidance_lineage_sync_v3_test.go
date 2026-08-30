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
	guidanceSyncV3Contract = "config/post-event181-development-guidance-lineage-sync-v3-contract.json"
	guidanceSyncV3Receipt  = "config/post-event181-development-guidance-lineage-sync-v3-validation-receipt.json"
	guidanceSyncV3Workflow = ".github/workflows/pr-post-event181-development-guidance-lineage-sync-v3-self-hosted-validation.yml"
	guidanceSyncV3Test     = "internal/projectgovernance/post_event181_development_guidance_lineage_sync_v3_test.go"
	guidanceSyncV3Root     = "AGENTS.md"
	guidanceSyncV3Codex    = ".codex/AGENTS.md"
	guidanceSyncV3Pred     = "config/post-event181-adaptive-proposal-pipeline-admission-v1-validation-receipt.json"
	guidanceSyncV3PredHash = "19736630300F2A5B7E9C1A6F05777EB6FF6EB6987427085B1F62A01CFBD4BED4"
	guidanceSyncV3PredHead = "bdaaa7a32369a9c1fb3b2f908611dfb3fa493ff6"
)

var guidanceSyncV3ContractKeys = []string{
	"bound_file_sha256", "canonical_gap_register_issue", "capture_authority_granted",
	"consumes_event_identity", "current_source_tree_privacy_scan_status", "development_only",
	"duplicate_key_rejection_required", "event182_authorized", "exact_contract_top_level_fields_required",
	"exact_receipt_top_level_fields_required", "exact_safety_boundary_required",
	"exact_validation_lanes_required", "execution_authority_granted", "full_repository_regression_required",
	"game_or_mo2_access_authorized", "gap_item", "go_mod_verify_required", "go_vet_required",
	"codex_guidance_path", "current_guidance_path", "governance_test_path", "latest_predecessor_resolution",
	"mutation_authority_granted", "operational_capacity_consumption_authorized", "planning_only",
	"predecessor_receipt_path", "predecessor_receipt_sha256", "production_merge_authorized",
	"public_release_authorized", "public_release_boundary", "public_snapshot_authorized", "read_only",
	"read_only_hardware_validation_required", "receipt_head_revalidation_required",
	"receipt_only_child_required", "reproducible_windows_runtime_identity_required", "safety_boundary",
	"schema_version", "scope", "self_hosted_codeql_sarif_required", "source_promotion_authorized",
	"status", "strict_unknown_field_rejection_required", "utf16_secret_scan_required",
	"utf8_secret_scan_required", "windows_race_qualification", "workflow_path",
}

var guidanceSyncV3ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version",
	"scope", "source_promotion_authorized", "status", "validation_lanes",
}

var guidanceSyncV3LaneKeys = []string{
	"canonical_formatting", "clean_tree", "codeql_sarif", "duplicate_key_rejection",
	"event182_authorized", "exact_contract_top_level_fields", "exact_guidance_markers",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary",
	"exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized", "go_mod_verify", "go_vet",
	"legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation", "source_promotion_authorized", "strict_unknown_field_rejection",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed",
	"windows_race_tests_executed",
}

func TestPostEvent181DevelopmentGuidanceLineageSyncV3ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := guidanceSyncV3Topology(t, root)

	raw := event176GitFileBytes(t, root, bindingRef, guidanceSyncV3Contract)
	contract, err := strictRepairObject(raw, guidanceSyncV3ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-development-guidance-lineage-sync-contract.v3" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_DEVELOPMENT_GUIDANCE_LINEAGE_SYNC_V3" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "REPOSITORY_SOURCE_OF_TRUTH_GUIDANCE" ||
		strictRepairString(contract, "status") != "GUIDANCE_LINEAGE_SYNC_ONLY" ||
		strictRepairString(contract, "latest_predecessor_resolution") != "LATEST_INDEPENDENTLY_REVALIDATED_NON_SELF_VALIDATING_RECEIPT" ||
		strictRepairString(contract, "windows_race_qualification") != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" ||
		strictRepairString(contract, "current_source_tree_privacy_scan_status") != "EXPECTED_FAIL_CLOSED" ||
		strictRepairBool(contract, "public_snapshot_authorized") {
		t.Fatal("development guidance lineage identity or public state drifted")
	}
	for _, key := range []string{
		"duplicate_key_rejection_required", "strict_unknown_field_rejection_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required", "full_repository_regression_required",
		"go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("required validation control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if strictRepairString(contract, "predecessor_receipt_path") != guidanceSyncV3Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != guidanceSyncV3PredHash ||
		guidanceSyncV3SHA256(event176CapabilityReadFile(t, root, guidanceSyncV3Pred)) != guidanceSyncV3PredHash ||
		strictRepairString(contract, "workflow_path") != guidanceSyncV3Workflow ||
		strictRepairString(contract, "governance_test_path") != guidanceSyncV3Test {
		t.Fatal("guidance predecessor or path binding drifted")
	}
	if strictRepairString(contract, "current_guidance_path") != guidanceSyncV3Root ||
		strictRepairString(contract, "codex_guidance_path") != guidanceSyncV3Codex {
		t.Fatal("guidance paths drifted")
	}

	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{guidanceSyncV3Root, guidanceSyncV3Codex, guidanceSyncV3Workflow, guidanceSyncV3Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) ||
			guidanceSyncV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted at implementation state: %s", path)
		}
	}

	rootGuidance := string(event176GitFileBytes(t, root, bindingRef, guidanceSyncV3Root))
	codexGuidance := string(event176GitFileBytes(t, root, bindingRef, guidanceSyncV3Codex))
	for _, marker := range []string{
		"latest accepted development predecessor is determined dynamically",
		"most recent receipt-containing development state",
		"config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json",
		"config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json",
		"config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json",
		"`BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN`",
		"Exact private development identities belong only in canonical private evidence",
		"Event182 remains unallocated and unauthorized.",
		"`PUBLIC_SNAPSHOT_BLOCKED` / `EXPECTED_FAIL_CLOSED`",
		"CONTINUE_BOUNDED_NON_EVENT_GOVERNANCE_AND_QUALITY_ENGINEERING_ONLY_EVENT182_UNAUTHORIZED",
	} {
		if !strings.Contains(rootGuidance, marker) {
			t.Fatalf("required root guidance marker missing: %s", marker)
		}
	}
	for _, marker := range []string{
		"Do not hardcode a historical checkpoint as the current predecessor.",
		"most recent receipt-containing state",
		"config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json",
		"config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json",
		"config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json",
		"`BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN`",
		"Event182 remains unallocated and unauthorized.",
		"Keep exact private repository, development commit/head, workflow/job/check-suite/artifact, and installation identities in private evidence only",
	} {
		if !strings.Contains(codexGuidance, marker) {
			t.Fatalf("required Codex guidance marker missing: %s", marker)
		}
	}
	for _, stale := range []string{
		"config/post-event181-clean-public-export-qualification-blockade-v1-validation-receipt.json",
		"Windows race remains `DEFERRED_NO_GCC`",
		"Event182 is the next unallocated product identity",
		"After the dedicated canonical post-allocation source-of-truth governance sync independently revalidates",
	} {
		if strings.Contains(rootGuidance, stale) || strings.Contains(codexGuidance, stale) {
			t.Fatalf("stale guidance marker remains: %s", stale)
		}
	}

	if receiptHead == "" {
		return
	}
	receipt, err := strictRepairObject(event176GitFileBytes(t, root, receiptHead, guidanceSyncV3Receipt), guidanceSyncV3ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-development-guidance-lineage-sync-validation-receipt.v3" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != guidanceSyncV3PredHash {
		t.Fatal("guidance receipt sequencing or predecessor drifted")
	}
	for _, key := range []string{
		"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized",
		"game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted",
		"mutation_authority_granted", "production_merge_authorized", "public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt widened authority: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))

	files := strictRepairMap(receipt, "implementation_file_sha256")
	wantFiles := []string{guidanceSyncV3Root, guidanceSyncV3Codex, guidanceSyncV3Contract, guidanceSyncV3Test}
	if err := strictRepairExactKeys(files, wantFiles); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantFiles {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) ||
			guidanceSyncV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, guidanceSyncV3LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range guidanceSyncV3LaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized",
			"operational_capacity_consumption_authorized", "production_merge_authorized",
			"public_release_authorized", "public_snapshot_authorized",
			"runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized",
			"windows_race_pass_claimed", "windows_race_tests_executed":
			if strictRepairBool(lanes, key) {
				t.Fatalf("receipt lane widened: %s", key)
			}
		case "windows_race":
			if strictRepairString(lanes, key) != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" {
				t.Fatalf("receipt windows_race drifted")
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181DevelopmentGuidanceLineageSyncV3RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, guidanceSyncV3Contract)
	for label, malformed := range map[string][]byte{
		"case-fold duplicate": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"duplicate","schema_version":`, 1)),
		"unknown field":       []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(malformed, guidanceSyncV3ContractKeys); err == nil {
			t.Fatalf("%s was accepted", label)
		}
	}
}

func guidanceSyncV3Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", guidanceSyncV3Workflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("guidance V3 workflow introduction count = %d, want 1", len(workflowTouch))
	}
	routing = workflowTouch[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != guidanceSyncV3PredHead {
		t.Fatal("guidance V3 routing is not a direct accepted predecessor-receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", guidanceSyncV3PredHead, routing)); len(delta) != 1 || delta[0] != guidanceSyncV3Workflow {
		t.Fatalf("guidance V3 routing delta = %v", delta)
	}

	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", guidanceSyncV3Receipt))
	if len(receiptTouch) > 1 {
		t.Fatal("guidance V3 receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		hp := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(hp) != 2 {
			t.Fatal("guidance V3 receipt head must have one parent")
		}
		bindingRef = hp[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != guidanceSyncV3Receipt {
			t.Fatal("guidance V3 receipt head is not receipt-only")
		}
	}
	ip := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(ip) != 2 || ip[1] != routing {
		t.Fatal("guidance V3 implementation is not a direct routing child")
	}
	got := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(got)
	want := []string{guidanceSyncV3Codex, guidanceSyncV3Contract, guidanceSyncV3Root, guidanceSyncV3Test}
	sort.Strings(want)
	if !reflectStringsEqual(got, want) {
		t.Fatalf("guidance V3 implementation delta = %v", got)
	}
	return routing, bindingRef, receiptHead
}

func guidanceSyncV3SHA256(b []byte) string {
	sum := sha256.Sum256(b)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func reflectStringsEqual(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}
