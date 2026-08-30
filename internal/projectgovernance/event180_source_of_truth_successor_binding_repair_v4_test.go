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
	successorBindingV4Contract = "config/event180-source-of-truth-successor-binding-repair-v4-contract.json"
	successorBindingV4Receipt  = "config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json"
	successorBindingV4Workflow = ".github/workflows/pr-event180-source-of-truth-successor-binding-repair-v4-self-hosted-validation.yml"
	successorBindingV4Test     = "internal/projectgovernance/event180_source_of_truth_successor_binding_repair_v4_test.go"
	successorBindingV4Fixed    = "internal/projectgovernance/event180_source_of_truth_strict_governance_repair_v3_test.go"
	successorBindingV4Pred     = "config/event180-source-of-truth-strict-governance-repair-v3-validation-receipt.json"
)

var successorBindingV4ContractKeys = []string{
	"authority_boundary", "bound_file_sha256", "consumes_event_identity", "defect_repaired", "development_only",
	"event181_allocation_eligible_after_independent_revalidation", "event182_authorized", "predecessor_receipt_path",
	"predecessor_receipt_sha256", "public_release_boundary", "receipt_binding", "schema_version", "scope",
	"strict_repair_test_path", "workflow_path",
}

func TestEvent180SourceOfTruthSuccessorBindingRepairV4ContractAndOptionalReceipt(t *testing.T) {
	root := repositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, successorBindingV4Contract)
	m, err := strictRepairObject(raw, successorBindingV4ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(m, "schema_version") != "modops.event180-source-of-truth-successor-binding-repair-contract.v4" ||
		strictRepairString(m, "scope") != "DEVELOPMENT_ONLY_POST_EVENT180_SOURCE_OF_TRUTH_SUCCESSOR_BINDING_REPAIR_V4" ||
		!strictRepairBool(m, "development_only") || strictRepairBool(m, "consumes_event_identity") ||
		!strictRepairBool(m, "event181_allocation_eligible_after_independent_revalidation") || strictRepairBool(m, "event182_authorized") ||
		strictRepairString(m, "defect_repaired") != "HISTORICAL_IMPLEMENTATION_BINDINGS_RESOLVE_AT_RECEIPT_PARENT_FOR_SUCCESSOR_HEADS" {
		t.Fatal("successor-binding V4 identity or authority drifted")
	}
	if strictRepairString(m, "predecessor_receipt_path") != successorBindingV4Pred ||
		strictRepairString(m, "workflow_path") != successorBindingV4Workflow ||
		strictRepairString(m, "strict_repair_test_path") != successorBindingV4Fixed {
		t.Fatal("successor-binding V4 path binding drifted")
	}
	assertStrictRepairHash(t, root, strictRepairString(m, "predecessor_receipt_sha256"), successorBindingV4Pred)
	assertStrictRepairClosed(t, strictRepairMap(m, "authority_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(m, "public_release_boundary"))

	bound := strictRepairMap(m, "bound_file_sha256")
	wantBound := []string{successorBindingV4Workflow, successorBindingV4Pred, successorBindingV4Fixed, successorBindingV4Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		assertStrictRepairHash(t, root, strictRepairString(bound, path), path)
	}

	predTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", successorBindingV4Pred))
	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", successorBindingV4Workflow))
	if len(predTouch) != 1 || len(workflowTouch) != 1 {
		t.Fatal("successor-binding V4 predecessor or workflow introduction is not unique")
	}
	routing := workflowTouch[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouch[0] {
		t.Fatal("successor-binding V4 routing is not direct V3 receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouch[0], routing)); len(delta) != 1 || delta[0] != successorBindingV4Workflow {
		t.Fatalf("successor-binding V4 routing delta: %v", delta)
	}

	bindingRef := "HEAD"
	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", successorBindingV4Receipt))
	if len(receiptTouch) > 1 {
		t.Fatal("successor-binding V4 receipt introduction is not unique")
	}
	if len(receiptTouch) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptTouch[0]))
		if len(parents) != 2 {
			t.Fatal("successor-binding V4 receipt must have one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptTouch[0])); len(delta) != 1 || delta[0] != successorBindingV4Receipt {
			t.Fatalf("successor-binding V4 receipt delta: %v", delta)
		}
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff", "--name-only", routing+".."+bindingRef))
	sort.Strings(implDelta)
	wantImpl := []string{successorBindingV4Contract, successorBindingV4Fixed, successorBindingV4Test}
	sort.Strings(wantImpl)
	if !reflect.DeepEqual(implDelta, wantImpl) {
		t.Fatalf("successor-binding V4 implementation delta: %v", implDelta)
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(successorBindingV4Receipt)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	r, err := strictRepairObject(receiptRaw, strictRepairReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(r, "status") != "VALIDATED_SUCCESSOR_BINDING_REPAIR_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(r, "development_only") || !strictRepairBool(r, "non_self_validating_receipt") ||
		!strictRepairBool(r, "implementation_validation_completed_before_receipt_creation") || strictRepairBool(r, "receipt_commit_validates_itself") ||
		!strictRepairBool(r, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("successor-binding V4 receipt sequencing drifted")
	}
	files := strictRepairMap(r, "implementation_file_sha256")
	wantFiles := []string{successorBindingV4Workflow, successorBindingV4Pred, successorBindingV4Fixed, successorBindingV4Test, successorBindingV4Contract}
	if err := strictRepairExactKeys(files, wantFiles); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantFiles {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("successor-binding V4 receipt binding mismatch: %s", path)
		}
	}
	lanes := strictRepairMap(r, "validation_lanes")
	if err := strictRepairExactKeys(lanes, strictRepairLaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range strictRepairLaneKeys {
		switch key {
		case "event181_allocation_authorized", "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized", "windows_race_pass_claimed", "windows_race_tests_executed":
			if strictRepairBool(lanes, key) {
				t.Fatalf("successor-binding V4 receipt widened %s", key)
			}
		case "windows_race":
			if got := strictRepairString(lanes, key); got != "PASS" && got != "DEFERRED_NO_GCC" {
				t.Fatalf("successor-binding V4 lane %s = %s", key, got)
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("successor-binding V4 lane %s is not PASS", key)
			}
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(r, "authority_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(r, "public_release_boundary"))
}
