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
	event179AllocationHardeningContractPath = "config/event179-allocation-evidence-descendant-hardening-v1-contract.json"
	event179AllocationHardeningReceiptPath  = "config/event179-allocation-evidence-descendant-hardening-v1-validation-receipt.json"
	event179AllocationHardeningWorkflowPath = ".github/workflows/pr-event179-allocation-evidence-descendant-hardening-v1-self-hosted-validation.yml"
	event179AllocationHardeningTestPath     = "internal/projectgovernance/event179_allocation_evidence_descendant_hardening_v1_test.go"
	event179AllocationHardeningScope        = "DEVELOPMENT_ONLY_EVENT179_ALLOCATION_EVIDENCE_DESCENDANT_HARDENING"
	event179PhaseEToFReceiptPath            = "config/event179-phase-e-to-phase-f-non-overlap-determination-v2-validation-receipt.json"
)

func TestEvent179AllocationEvidenceDescendantHardeningV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contractRaw := event176CapabilityReadFile(t, root, event179AllocationHardeningContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, contractRaw)
	contract := event176NonOverlapObject(t, contractRaw)

	if event176NonOverlapString(t, contract, "schema_version") != "modops.event179-allocation-evidence-descendant-hardening-contract.v1" ||
		event176NonOverlapInt(t, contract, "event") != 179 || event176NonOverlapInt(t, contract, "successor_event") != 180 ||
		event176NonOverlapString(t, contract, "scope") != event179AllocationHardeningScope || !event176NonOverlapBool(t, contract, "development_only") ||
		!event176NonOverlapBool(t, contract, "planning_only") || !event176NonOverlapBool(t, contract, "model_only") || event176NonOverlapBool(t, contract, "production_scope_included") {
		t.Fatal("Event179 allocation hardening identity or development boundary drifted")
	}
	if event176NonOverlapString(t, contract, "predecessor_non_overlap_receipt_path") != event179PhaseEToFReceiptPath ||
		event176NonOverlapString(t, contract, "target_allocation_receipt_path") != event179V1ReceiptPath ||
		!event176NonOverlapBool(t, contract, "historical_contract_bindings_validate_at_receipt_parent_when_receipt_exists") ||
		!event176NonOverlapBool(t, contract, "current_head_must_descend_from_receipt_introduction") ||
		!event176NonOverlapBool(t, contract, "target_receipt_bytes_must_remain_immutable") ||
		!event176NonOverlapBool(t, contract, "event179_allocation_identity_must_remain_exact") ||
		!event176NonOverlapBool(t, contract, "descendant_allocations_after_event179_allowed") ||
		!event176NonOverlapBool(t, contract, "next_unallocated_event_may_advance_beyond_180") ||
		event176NonOverlapBool(t, contract, "historical_registry_snapshot_required_on_descendant_head") ||
		event176NonOverlapBool(t, contract, "test_skip_or_receipt_rewrite_allowed") {
		t.Fatal("Event179 descendant-hardening semantics drifted")
	}
	if event176NonOverlapString(t, contract, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, contract, "phase_e_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, contract, "phase_f_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, contract, "phase_f_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, contract, "runtime_evidence_substitution_allowed") || event176NonOverlapBool(t, contract, "runtime_authority_granted") {
		t.Fatal("Event179 hardening widened runtime evidence or authority")
	}
	if event176NonOverlapString(t, contract, "workflow_path") != event179AllocationHardeningWorkflowPath ||
		event176NonOverlapString(t, contract, "target_test_path") != event179V1TestPath ||
		event176NonOverlapString(t, contract, "hardening_test_path") != event179AllocationHardeningTestPath {
		t.Fatal("Event179 hardening path binding drifted")
	}
	rb := event176NonOverlapMap(t, contract, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event179AllocationHardeningReceiptPath || event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") || !event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_pre_receipt_head") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") || event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("Event179 hardening receipt binding drifted")
	}
	event176NonOverlapAssertBoundaries(t, contract)

	targetRaw := event176CapabilityReadFile(t, root, event179V1TestPath)
	targetText := string(targetRaw)
	for _, marker := range []string{
		`len(registry.ActiveAllocations) < 7`,
		`registry.NextUnallocatedEvent < 180`,
		`var historicalRegistry projectEventRegistry`,
		`len(historicalRegistry.ActiveAllocations) != 7`,
		`historicalRegistry.NextUnallocatedEvent != 180`,
		`event176GitFileBytes(t, root, bindingRef, p)`,
	} {
		if !strings.Contains(targetText, marker) {
			t.Fatalf("Event179 hardened allocation test missing marker %q", marker)
		}
	}
	if strings.Contains(targetText, `len(registry.ActiveAllocations) != 7 || registry.NextUnallocatedEvent != 180`) {
		t.Fatal("Event179 allocation test retained exact descendant snapshot blocker")
	}

	predIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event179PhaseEToFReceiptPath))
	if len(predIntroductions) != 1 {
		t.Fatalf("Event179 Phase E-to-F V2 receipt introductions: %v", predIntroductions)
	}
	workflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event179AllocationHardeningWorkflowPath))
	if len(workflowIntroductions) != 1 {
		t.Fatalf("Event179 hardening workflow introductions: %v", workflowIntroductions)
	}
	routingCommit := workflowIntroductions[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingCommit))
	if len(routingParents) != 2 || routingParents[1] != predIntroductions[0] {
		t.Fatal("Event179 hardening routing is not a direct child of the latest Event179 determination receipt")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predIntroductions[0], routingCommit))
	if len(routingDelta) != 1 || routingDelta[0] != event179AllocationHardeningWorkflowPath {
		t.Fatalf("Event179 hardening routing is not workflow-only: %v", routingDelta)
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", routingCommit, "HEAD")

	targetReceiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event179V1ReceiptPath))
	if len(targetReceiptIntroductions) != 1 {
		t.Fatalf("Event179 allocation receipt introductions: %v", targetReceiptIntroductions)
	}
	targetReceiptCommit := targetReceiptIntroductions[0]
	if gitOutput(t, root, "rev-parse", targetReceiptCommit+":"+event179V1ReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event179V1ReceiptPath) {
		t.Fatal("Event179 allocation receipt bytes changed after introduction")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", targetReceiptCommit, "HEAD")

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event179AllocationHardeningReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt := event176NonOverlapObject(t, receiptRaw)
	if event176NonOverlapString(t, receipt, "schema_version") != "modops.event179-allocation-evidence-descendant-hardening-validation-receipt.v1" ||
		event176NonOverlapInt(t, receipt, "event") != 179 || event176NonOverlapInt(t, receipt, "successor_event") != 180 ||
		event176NonOverlapString(t, receipt, "scope") != event179AllocationHardeningScope || !event176NonOverlapBool(t, receipt, "development_only") ||
		!event176NonOverlapBool(t, receipt, "planning_only") || !event176NonOverlapBool(t, receipt, "model_only") || event176NonOverlapBool(t, receipt, "production_scope_included") ||
		event176NonOverlapString(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, receipt, "non_self_validating_receipt") || !event176NonOverlapBool(t, receipt, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, receipt, "receipt_commit_validates_itself") || !event176NonOverlapBool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event179 hardening receipt identity or sequencing drifted")
	}
	event176NonOverlapAssertBoundaries(t, receipt)

	wantReceiptPaths := []string{
		event179AllocationHardeningWorkflowPath,
		event179PhaseEToFReceiptPath,
		event179V1ReceiptPath,
		event179V1TestPath,
		event179AllocationHardeningContractPath,
		event179AllocationHardeningTestPath,
	}
	sort.Strings(wantReceiptPaths)
	files := event176NonOverlapMap(t, receipt, "implementation_file_sha256")
	gotKeys := make([]string, 0, len(files))
	for k := range files {
		gotKeys = append(gotKeys, k)
	}
	sort.Strings(gotKeys)
	if !reflect.DeepEqual(gotKeys, wantReceiptPaths) {
		t.Fatalf("Event179 hardening receipt file set = %#v, want %#v", gotKeys, wantReceiptPaths)
	}
	if _, selfBound := files[event179AllocationHardeningReceiptPath]; selfBound {
		t.Fatal("Event179 hardening receipt may not bind itself")
	}

	receiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event179AllocationHardeningReceiptPath))
	if len(receiptIntroductions) != 1 {
		t.Fatalf("Event179 hardening receipt introductions: %v", receiptIntroductions)
	}
	receiptCommit := receiptIntroductions[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 {
		t.Fatal("Event179 hardening receipt must have exactly one parent")
	}
	implementationParent := parents[1]
	changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationParent, receiptCommit))
	if len(changed) != 1 || changed[0] != event179AllocationHardeningReceiptPath {
		t.Fatalf("Event179 hardening receipt is not receipt-only: %v", changed)
	}
	for _, path := range wantReceiptPaths {
		want := event176NonOverlapString(t, files, path)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, implementationParent, path)) != want {
			t.Fatalf("Event179 hardening receipt parent binding mismatch: %s", path)
		}
	}
	if gitOutput(t, root, "rev-parse", receiptCommit+":"+event179AllocationHardeningReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event179AllocationHardeningReceiptPath) {
		t.Fatal("Event179 hardening receipt bytes changed after introduction")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")

	lanes := event176NonOverlapMap(t, receipt, "validation_lanes")
	for _, lane := range []string{
		"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips",
		"utf8_secret_scan", "utf16_secret_scan", "event179_allocation_evidence_descendant_hardening", "event179_allocation_receipt_bytes_immutable",
		"legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if event176NonOverlapString(t, lanes, lane) != "PASS" {
			t.Fatalf("Event179 hardening receipt lane is not PASS: %s", lane)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_f_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_f_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_input_capture_write_or_launch_authority_granted") {
		t.Fatal("Event179 hardening receipt widened runtime evidence or authority")
	}
	raceState := event176NonOverlapString(t, lanes, "windows_race")
	raceExecuted := event176NonOverlapBool(t, lanes, "windows_race_tests_executed")
	racePassClaimed := event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")
	if (traceState == "DEFERRED_NO_GCC" && (raceExecuted || racePassClaimed)) || (traceState == "PASS" && (!raceExecuted || !racePassClaimed)) || (traceState != "DEFERRED_NO_GCC" && traceState != "PASS") {
		t.Fatal("Event179 hardening Windows race classification is untruthful")
	}
}
