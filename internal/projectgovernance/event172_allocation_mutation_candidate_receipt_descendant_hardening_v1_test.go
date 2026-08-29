package projectgovernance

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const event172MutationCandidateReceiptHardeningContractPath = "config/event172-allocation-mutation-candidate-receipt-descendant-hardening-v1-contract.json"
const event172MutationCandidateReceiptHardeningReceiptPath = "config/event172-allocation-mutation-candidate-receipt-descendant-hardening-v1-validation-receipt.json"
const event172MutationCandidateReceiptHardeningWorkflowPath = ".github/workflows/pr-event172-allocation-mutation-candidate-receipt-descendant-hardening-v1-self-hosted-validation.yml"

func TestEvent172AllocationMutationCandidateReceiptDescendantHardeningV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contract := event172ReadObject(t, filepath.Join(root, filepath.FromSlash(event172MutationCandidateReceiptHardeningContractPath)))
	if event172String(t, contract, "schema_version") != "modops.event172-allocation-mutation-candidate-receipt-descendant-hardening-v1-contract.v1" || event172String(t, contract, "scope") != "DEVELOPMENT_ONLY_EVENT172_ALLOCATION_MUTATION_CANDIDATE_RECEIPT_DESCENDANT_HARDENING" || !event172Bool(t, contract, "development_only") || !event172Bool(t, contract, "planning_only") || event172Bool(t, contract, "production_scope_included") {
		t.Fatal("Event172 mutation-candidate receipt hardening identity or authority boundary drifted")
	}

	candidateReceiptCommit := event172String(t, contract, "candidate_receipt_commit_sha")
	candidateReceiptBlob := event172String(t, contract, "candidate_receipt_blob_sha")
	routingHead := event172String(t, contract, "routing_base_head")
	workflowBlob := event172String(t, contract, "workflow_blob_sha")
	for _, value := range []string{candidateReceiptCommit, candidateReceiptBlob, event172String(t, contract, "candidate_contract_blob_sha"), event172String(t, contract, "candidate_test_blob_sha"), event172String(t, contract, "registry_blob_sha"), routingHead, workflowBlob} {
		if !event172MutationCandidateSHA40.MatchString(value) {
			t.Fatalf("Event172 receipt-hardening Git identity is invalid: %q", value)
		}
	}
	if event172String(t, contract, "candidate_receipt_path") != event172MutationCandidateReceiptPath || event172String(t, contract, "candidate_contract_path") != event172MutationCandidateContractPath || event172String(t, contract, "candidate_test_path") != "internal/projectgovernance/event172_authorization_request_allocation_mutation_candidate_v1_test.go" || event172String(t, contract, "registry_path") != registryPath || event172String(t, contract, "workflow_path") != event172MutationCandidateReceiptHardeningWorkflowPath {
		t.Fatal("Event172 receipt-hardening bound path drifted")
	}
	for _, key := range []string{"candidate_receipt_single_introduction_required", "candidate_receipt_bytes_immutable_on_descendants", "candidate_receipt_head_must_be_ancestor", "registry_must_remain_unchanged", "atomic_registry_mutation_still_required", "post_mutation_independent_validation_required", "fresh_external_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_still_required", "separate_authorization_admission_gate_still_required", "separate_runtime_operational_execution_gate_still_required"} {
		if !event172Bool(t, contract, key) {
			t.Fatalf("required Event172 receipt-hardening fail-closed gate disabled: %s", key)
		}
	}
	event172AssertBoundaryClosed(t, event172Object(t, contract, "public_release_boundary"), event172Object(t, contract, "safety_boundary"))
	event172AssertReceiptHardeningBinding(t, event172Object(t, contract, "receipt_binding"))

	historicalReceipt := event172ReadObject(t, filepath.Join(root, filepath.FromSlash(event172MutationCandidateReceiptHardeningReceiptPath)))
	historicalBindingRef := event172String(t, historicalReceipt, "implementation_validation_head")
	if !event172MutationCandidateSHA40.MatchString(historicalBindingRef) {
		t.Fatal("Event172 mutation-candidate receipt-hardening historical implementation binding is invalid")
	}

	introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event172MutationCandidateReceiptPath))
	if len(introductions) != 1 || introductions[0] != candidateReceiptCommit {
		t.Fatalf("Event172 mutation-candidate receipt introduction drifted: %v", introductions)
	}
	if gitOutput(t, root, "rev-parse", candidateReceiptCommit+":"+event172MutationCandidateReceiptPath) != candidateReceiptBlob || gitOutput(t, root, "rev-parse", "HEAD:"+event172MutationCandidateReceiptPath) != candidateReceiptBlob {
		t.Fatal("Event172 mutation-candidate receipt bytes changed on descendant")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", candidateReceiptCommit, "HEAD")
	if gitOutput(t, root, "rev-parse", historicalBindingRef+":"+event172MutationCandidateContractPath) != event172String(t, contract, "candidate_contract_blob_sha") || gitOutput(t, root, "rev-parse", historicalBindingRef+":internal/projectgovernance/event172_authorization_request_allocation_mutation_candidate_v1_test.go") != event172String(t, contract, "candidate_test_blob_sha") || gitOutput(t, root, "rev-parse", historicalBindingRef+":"+registryPath) != event172String(t, contract, "registry_blob_sha") {
		t.Fatal("Event172 mutation-candidate historical bound implementation bytes drifted")
	}
	if gitOutput(t, root, "rev-parse", routingHead+":"+event172MutationCandidateReceiptHardeningWorkflowPath) != workflowBlob || gitOutput(t, root, "rev-parse", "HEAD:"+event172MutationCandidateReceiptHardeningWorkflowPath) != workflowBlob {
		t.Fatal("Event172 receipt-hardening workflow binding drifted")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff", "--name-only", candidateReceiptCommit+"..."+routingHead))
	if len(routingDelta) != 1 || routingDelta[0] != event172MutationCandidateReceiptHardeningWorkflowPath {
		t.Fatalf("Event172 receipt-hardening routing lineage is not workflow-only: %v", routingDelta)
	}

	var registry projectEventRegistry
	historicalRegistryBytes := []byte(gitOutput(t, root, "show", historicalBindingRef+":"+registryPath))
	if err := decodeStrictJSON(historicalRegistryBytes, &registry); err != nil {
		t.Fatalf("decode historical canonical registry: %v", err)
	}
	if registry.LatestValidatedEvent != 170 || registry.HistoricalEventRange.LastEvent != 170 || len(registry.ActiveAllocations) != 1 || registry.ActiveAllocations[0].TrackID != "event171-runtime-operational-execution-policy-decision" || registry.ActiveAllocations[0].FirstEvent != 171 || registry.ActiveAllocations[0].LastEvent != 171 || registry.NextUnallocatedEvent != 172 || registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("historically bound canonical registry changed during Event172 receipt descendant hardening")
	}
	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash("scripts/check_public_privacy.py"))); err != nil {
		t.Fatalf("required future public-snapshot privacy checker is unavailable: %v", err)
	}

	receiptFile := filepath.Join(root, filepath.FromSlash(event172MutationCandidateReceiptHardeningReceiptPath))
	if _, err := os.Stat(receiptFile); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("stat optional Event172 receipt-hardening validation receipt: %v", err)
	}
	receipt := event172ReadObject(t, receiptFile)
	if event172String(t, receipt, "schema_version") != "modops.event172-allocation-mutation-candidate-receipt-descendant-hardening-v1-validation-receipt.v1" || event172String(t, receipt, "scope") != event172String(t, contract, "scope") || !event172Bool(t, receipt, "development_only") || !event172Bool(t, receipt, "planning_only") || event172Bool(t, receipt, "production_scope_included") || event172String(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event172Bool(t, receipt, "non_self_validating_receipt") || !event172Bool(t, receipt, "implementation_validation_completed_before_receipt_creation") || event172Bool(t, receipt, "receipt_commit_validates_itself") || !event172Bool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event172 receipt-hardening validation receipt identity or sequencing drifted")
	}
	implementationHead := event172String(t, receipt, "implementation_validation_head")
	if !event172MutationCandidateSHA40.MatchString(implementationHead) || event172String(t, receipt, "routing_base_head") != routingHead || event172String(t, receipt, "candidate_receipt_commit_sha") != candidateReceiptCommit || event172String(t, receipt, "candidate_receipt_blob_sha") != candidateReceiptBlob {
		t.Fatal("Event172 receipt-hardening immutable receipt evidence drifted")
	}
	event172AssertBoundaryClosed(t, event172Object(t, receipt, "public_release_boundary"), event172Object(t, receipt, "safety_boundary"))
	event172AssertReceiptHardeningBinding(t, event172Object(t, receipt, "receipt_binding"))
	lanes := event172Object(t, receipt, "validation_lanes")
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event172_mutation_candidate_receipt_immutability", "event172_registry_unchanged", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event172String(t, lanes, lane) != "PASS" {
			t.Fatalf("Event172 receipt-hardening validation lane %s is not PASS", lane)
		}
	}
	if event172String(t, lanes, "windows_race") != "DEFERRED_NO_GCC" || event172Bool(t, lanes, "windows_race_tests_executed") || event172Bool(t, lanes, "windows_race_pass_claimed") {
		t.Fatal("Event172 receipt-hardening Windows race evidence is untruthful")
	}
	receiptBindings := event172Object(t, receipt, "bound_files")
	if _, selfBound := receiptBindings[event172MutationCandidateReceiptHardeningReceiptPath]; selfBound {
		t.Fatal("Event172 receipt-hardening validation receipt must not bind itself")
	}
	for path := range receiptBindings {
		blob := event172String(t, event172Object(t, receiptBindings, path), "git_blob_sha")
		if !event172MutationCandidateSHA40.MatchString(blob) || gitOutput(t, root, "rev-parse", implementationHead+":"+path) != blob {
			t.Fatalf("Event172 receipt-hardening bound blob drifted: %s", path)
		}
	}
	hardeningIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event172MutationCandidateReceiptHardeningReceiptPath))
	if len(hardeningIntroductions) != 1 {
		t.Fatalf("Event172 receipt-hardening validation receipt introductions: %v", hardeningIntroductions)
	}
	hardeningReceiptCommit := hardeningIntroductions[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", hardeningReceiptCommit))
	if len(parents) != 2 || parents[1] != implementationHead {
		t.Fatal("Event172 receipt-hardening validation receipt parent drifted")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", routingHead, implementationHead)
	implementationDelta := nonEmptyLines(gitOutput(t, root, "diff", "--name-only", routingHead+"..."+implementationHead))
	if len(implementationDelta) != 2 || !contains(implementationDelta, event172MutationCandidateReceiptHardeningContractPath) || !contains(implementationDelta, "internal/projectgovernance/event172_allocation_mutation_candidate_receipt_descendant_hardening_v1_test.go") {
		t.Fatalf("Event172 receipt-hardening implementation delta drifted: %v", implementationDelta)
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, hardeningReceiptCommit)); len(delta) != 1 || delta[0] != event172MutationCandidateReceiptHardeningReceiptPath {
		t.Fatalf("Event172 receipt-hardening validation receipt is not receipt-only: %v", delta)
	}
	if gitOutput(t, root, "rev-parse", hardeningReceiptCommit+":"+event172MutationCandidateReceiptHardeningReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event172MutationCandidateReceiptHardeningReceiptPath) {
		t.Fatal("Event172 receipt-hardening validation receipt bytes changed after introduction")
	}
}

func event172AssertReceiptHardeningBinding(t *testing.T, binding map[string]any) {
	t.Helper()
	if event172String(t, binding, "receipt_path") != event172MutationCandidateReceiptHardeningReceiptPath || !event172Bool(t, binding, "receipt_may_not_bind_itself") || !event172Bool(t, binding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event172Bool(t, binding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event172 mutation-candidate receipt hardening binding policy drifted")
	}
}
