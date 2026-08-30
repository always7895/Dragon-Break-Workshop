package projectgovernance

import (
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"sort"
	"strings"
	"testing"
)

const (
	event180GovSyncContractPath = "config/event180-source-of-truth-governance-sync-v1-contract.json"
	event180GovSyncReceiptPath  = "config/event180-source-of-truth-governance-sync-v1-validation-receipt.json"
	event180GovSyncWorkflowPath = ".github/workflows/pr-event180-source-of-truth-governance-sync-v1-self-hosted-validation.yml"
	event180GovSyncAgentsPath   = "AGENTS.md"
	event180GovSyncProjectPath  = "docs/PROJECT_GOVERNANCE.md"
	event180GovSyncCodexPath    = ".codex/AGENTS.md"
	event180GovSyncTestPath     = "internal/projectgovernance/event180_source_of_truth_governance_sync_v1_test.go"

	event180GovSyncPredecessorReceiptPath  = "config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json"
	event180GovSyncPredecessorContractPath = "config/event180-phase-f-to-phase-g-non-overlap-determination-v3-contract.json"
	event180GovSyncPredecessorWorkflowPath = ".github/workflows/pr-event180-phase-f-to-phase-g-non-overlap-determination-v3-self-hosted-validation.yml"
)

func TestEvent180SourceOfTruthGovernanceSyncV1ContractGuidanceAndTopology(t *testing.T) {
	root := repositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event180GovSyncContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)

	if event176NonOverlapString(t, m, "schema_version") != "modops.event180-source-of-truth-governance-sync-contract.v1" ||
		event176NonOverlapInt(t, m, "predecessor_event") != 180 ||
		event176NonOverlapInt(t, m, "next_product_event") != 181 ||
		event176NonOverlapString(t, m, "scope") != "DEVELOPMENT_ONLY_POST_EVENT180_SOURCE_OF_TRUTH_GOVERNANCE_SYNC_V1" ||
		!event176NonOverlapBool(t, m, "development_only") ||
		event176NonOverlapBool(t, m, "consumes_event_identity") {
		t.Fatal("governance-sync identity is invalid")
	}

	if event176NonOverlapString(t, m, "predecessor_receipt_path") != event180GovSyncPredecessorReceiptPath ||
		event176NonOverlapString(t, m, "predecessor_receipt_sha256") != "AE1F40C10A54A91E86386F8D0FC4DEA7907F1233CA410AE4D80FC7882B4F0A81" ||
		event176NonOverlapString(t, m, "predecessor_contract_path") != event180GovSyncPredecessorContractPath ||
		event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, m, "phase_e_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_f_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_g_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" {
		t.Fatal("governance-sync predecessor or runtime evidence state drifted")
	}
	if event176CapabilitySHA256(event176CapabilityReadFile(t, root, event180GovSyncPredecessorReceiptPath)) !=
		event176NonOverlapString(t, m, "predecessor_receipt_sha256") {
		t.Fatal("accepted Phase F-to-G determination receipt bytes drifted")
	}

	if !event176NonOverlapBool(t, m, "source_of_truth_sync_required_before_event181_allocation") ||
		!event176NonOverlapBool(t, m, "event181_allocation_eligible_only_after_independent_receipt_head_revalidation") ||
		!event176NonOverlapBool(t, m, "event181_allocation_must_remain_model_only") ||
		event176NonOverlapBool(t, m, "event181_may_claim_runtime_authorization_or_runtime_evidence") {
		t.Fatal("Event181 sequencing widened")
	}

	wantGuidance := []string{event180GovSyncAgentsPath, event180GovSyncProjectPath, event180GovSyncCodexPath}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "guidance_paths"), wantGuidance) {
		t.Fatal("guidance path set drifted")
	}
	bound := event176NonOverlapMap(t, m, "bound_file_sha256")
	wantBound := []string{
		event180GovSyncAgentsPath,
		event180GovSyncProjectPath,
		event180GovSyncCodexPath,
		event180GovSyncTestPath,
	}
	event176NonOverlapKeys(t, bound, wantBound)
	contractIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180GovSyncContractPath))
	if len(contractIntroductions) != 1 {
		t.Fatalf("governance-sync contract introductions: %v", contractIntroductions)
	}
	contractBindingRef := contractIntroductions[0]
	for _, p := range wantBound {
		want := event176NonOverlapString(t, bound, p)
		if !event176CapabilityValidSHA256(want) ||
			event176CapabilitySHA256(event176GitFileBytes(t, root, contractBindingRef, p)) != want {
			t.Fatalf("governance-sync byte binding mismatch: %s", p)
		}
	}

	for _, p := range wantGuidance {
		content := event176CapabilityReadFile(t, root, p)
		event176CapabilityAssertPublicFacingPrivacyShape(t, content)
		assertGovernanceGuidancePrivacy(t, p, string(content))
	}
	assertGovernanceGuidanceSemantics(t, event180GovSyncAgentsPath, string(event176CapabilityReadFile(t, root, event180GovSyncAgentsPath)))
	assertGovernanceGuidanceSemantics(t, event180GovSyncProjectPath, string(event176CapabilityReadFile(t, root, event180GovSyncProjectPath)))
	assertGovernanceGuidanceSemantics(t, event180GovSyncCodexPath, string(event176CapabilityReadFile(t, root, event180GovSyncCodexPath)))

	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event180GovSyncReceiptPath ||
		event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") ||
		!event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") ||
		event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("governance-sync receipt policy invalid")
	}
	event176NonOverlapAssertBoundaries(t, m)

	predecessorReceiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180GovSyncPredecessorReceiptPath))
	if len(predecessorReceiptIntroductions) != 1 {
		t.Fatalf("predecessor receipt introductions: %v", predecessorReceiptIntroductions)
	}
	predecessorReceipt := predecessorReceiptIntroductions[0]
	predecessorParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", predecessorReceipt))
	if len(predecessorParents) != 2 {
		t.Fatal("predecessor receipt must have exactly one parent")
	}
	predecessorImplementation := predecessorParents[1]
	predecessorReceiptDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predecessorImplementation, predecessorReceipt))
	if len(predecessorReceiptDelta) != 1 || predecessorReceiptDelta[0] != event180GovSyncPredecessorReceiptPath {
		t.Fatalf("predecessor receipt is not receipt-only: %v", predecessorReceiptDelta)
	}
	predecessorWorkflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180GovSyncPredecessorWorkflowPath))
	if len(predecessorWorkflowIntroductions) != 1 {
		t.Fatalf("predecessor workflow introductions: %v", predecessorWorkflowIntroductions)
	}
	predecessorRouting := predecessorWorkflowIntroductions[0]
	predecessorImplementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", predecessorImplementation))
	if len(predecessorImplementationParents) != 2 || predecessorImplementationParents[1] != predecessorRouting {
		t.Fatal("predecessor implementation is not one direct routing child")
	}
	predecessorWorkflowTree := gitOutput(t, root, "rev-parse", predecessorRouting+":.github/workflows")
	if gitOutput(t, root, "rev-parse", predecessorImplementation+":.github/workflows") != predecessorWorkflowTree ||
		gitOutput(t, root, "rev-parse", predecessorReceipt+":.github/workflows") != predecessorWorkflowTree {
		t.Fatal("predecessor workflow tree drifted")
	}
	if gitOutput(t, root, "rev-parse", predecessorReceipt+":"+event180GovSyncPredecessorReceiptPath) !=
		gitOutput(t, root, "rev-parse", "HEAD:"+event180GovSyncPredecessorReceiptPath) {
		t.Fatal("predecessor receipt bytes changed on descendant")
	}

	workflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180GovSyncWorkflowPath))
	if len(workflowIntroductions) != 1 {
		t.Fatalf("governance-sync workflow introductions: %v", workflowIntroductions)
	}
	routing := workflowIntroductions[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predecessorReceipt {
		t.Fatal("governance-sync routing is not a direct accepted-predecessor child")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predecessorReceipt, routing))
	if len(routingDelta) != 1 || routingDelta[0] != event180GovSyncWorkflowPath {
		t.Fatalf("governance-sync routing is not workflow-only: %v", routingDelta)
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event180GovSyncReceiptPath)))
	receiptPresent := err == nil
	if err != nil && !os.IsNotExist(err) {
		t.Fatal(err)
	}
	implementation := gitOutput(t, root, "rev-parse", "HEAD")
	var receiptCommit string
	if receiptPresent {
		receiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180GovSyncReceiptPath))
		if len(receiptIntroductions) != 1 {
			t.Fatalf("governance-sync receipt introductions: %v", receiptIntroductions)
		}
		receiptCommit = receiptIntroductions[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
		if len(receiptParents) != 2 {
			t.Fatal("governance-sync receipt must have exactly one parent")
		}
		implementation = receiptParents[1]
		receiptDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementation, receiptCommit))
		if len(receiptDelta) != 1 || receiptDelta[0] != event180GovSyncReceiptPath {
			t.Fatalf("governance-sync receipt is not receipt-only: %v", receiptDelta)
		}
		if gitOutput(t, root, "rev-parse", receiptCommit+":"+event180GovSyncReceiptPath) !=
			gitOutput(t, root, "rev-parse", "HEAD:"+event180GovSyncReceiptPath) {
			t.Fatal("governance-sync receipt bytes changed after introduction")
		}
	}
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", implementation))
	if len(implementationParents) != 2 || implementationParents[1] != routing {
		t.Fatal("governance-sync implementation is not exactly one direct routing child")
	}
	implementationDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, implementation))
	sort.Strings(implementationDelta)
	wantImplementationDelta := []string{
		event180GovSyncAgentsPath,
		event180GovSyncProjectPath,
		event180GovSyncCodexPath,
		event180GovSyncContractPath,
		event180GovSyncTestPath,
	}
	sort.Strings(wantImplementationDelta)
	if !reflect.DeepEqual(implementationDelta, wantImplementationDelta) {
		t.Fatalf("governance-sync implementation delta = %v, want %v", implementationDelta, wantImplementationDelta)
	}
	workflowTree := gitOutput(t, root, "rev-parse", routing+":.github/workflows")
	if gitOutput(t, root, "rev-parse", implementation+":.github/workflows") != workflowTree {
		t.Fatal("governance-sync implementation workflow tree drifted")
	}
	if receiptPresent && gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") != workflowTree {
		t.Fatal("governance-sync receipt workflow tree drifted")
	}

	if !receiptPresent {
		return
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt := event176NonOverlapObject(t, receiptRaw)
	if event176NonOverlapString(t, receipt, "schema_version") != "modops.event180-source-of-truth-governance-sync-validation-receipt.v1" ||
		event176NonOverlapString(t, receipt, "status") != "VALIDATED_GOVERNANCE_SYNC_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, receipt, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, receipt, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, receipt, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("governance-sync receipt identity invalid")
	}
	files := event176NonOverlapMap(t, receipt, "implementation_file_sha256")
	wantFiles := []string{
		event180GovSyncWorkflowPath,
		event180GovSyncPredecessorReceiptPath,
		event180GovSyncAgentsPath,
		event180GovSyncProjectPath,
		event180GovSyncCodexPath,
		event180GovSyncContractPath,
		event180GovSyncTestPath,
	}
	event176NonOverlapKeys(t, files, wantFiles)
	if _, selfBound := files[event180GovSyncReceiptPath]; selfBound {
		t.Fatal("governance-sync receipt may not bind itself")
	}
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) ||
			event176CapabilitySHA256(event176GitFileBytes(t, root, implementation, p)) != want {
			t.Fatalf("governance-sync receipt parent binding mismatch: %s", p)
		}
	}
	lanes := event176NonOverlapMap(t, receipt, "validation_lanes")
	for _, k := range []string{
		"exact_head_checkout", "scheme_b_isolation", "predecessor_topology", "predecessor_actions_chronology",
		"direct_implementation_topology", "canonical_formatting", "go_mod_verify",
		"full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan",
		"source_of_truth_governance_sync_v1", "legacy_3000_5000_scale_continuity", "go_vet",
		"reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("governance-sync receipt lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_f_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_or_production_authority_granted") {
		t.Fatal("governance-sync receipt widens evidence or authority")
	}
	race := event176NonOverlapString(t, lanes, "windows_race")
	executed := event176NonOverlapBool(t, lanes, "windows_race_tests_executed")
	claimed := event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")
	if (race == "DEFERRED_NO_GCC" && (executed || claimed)) ||
		(race == "PASS" && (!executed || !claimed)) ||
		(race != "DEFERRED_NO_GCC" && race != "PASS") {
		t.Fatal("governance-sync Windows race classification is untruthful")
	}
	if !event176NonOverlapBool(t, receipt, "event181_allocation_eligible_after_independent_revalidation") ||
		!event176NonOverlapBool(t, receipt, "event181_allocation_must_remain_model_only") ||
		event176NonOverlapBool(t, receipt, "event181_may_claim_runtime_authorization_or_runtime_evidence") {
		t.Fatal("governance-sync receipt widens Event181 sequencing")
	}
	event176NonOverlapAssertBoundaries(t, receipt)
}

func assertGovernanceGuidancePrivacy(t *testing.T, path, content string) {
	t.Helper()
	if regexp.MustCompile(`(?i)\b[0-9a-f]{40}\b`).MatchString(content) {
		t.Fatalf("%s contains a project-internal commit/head identity", path)
	}
	for _, forbidden := range []string{
		"github.com/", "api.github.com/", "private-repository", "runner_name", "check_suite_id",
		"artifact_id", "workflow_id", "job_id", "pull/", "refs/heads/", `:\Users\`, "/home/",
	} {
		if strings.Contains(strings.ToLower(content), strings.ToLower(forbidden)) {
			t.Fatalf("%s contains forbidden public-facing development identity pattern %q", path, forbidden)
		}
	}
}

func assertGovernanceGuidanceSemantics(t *testing.T, path, content string) {
	t.Helper()
	for _, required := range []string{
		"Event90",
		"Event180",
		"Event181",
		"OUTSTANDING_NOT_SUBSTITUTED",
		"RUNTIME_UNKNOWN",
		"SYNTHETIC_ISOLATED_ONLY",
		"config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json",
		"scripts/check_public_privacy.py",
	} {
		if !strings.Contains(content, required) {
			t.Fatalf("%s missing required governance semantic %q", path, required)
		}
	}
}
