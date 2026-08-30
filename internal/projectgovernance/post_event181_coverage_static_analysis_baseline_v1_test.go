package projectgovernance

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/coveragebaseline"
)

const (
	coverageBaselineV1Contract = "config/post-event181-coverage-static-analysis-baseline-v1-contract.json"
	coverageBaselineV1Receipt  = "config/post-event181-coverage-static-analysis-baseline-v1-validation-receipt.json"
	coverageBaselineV1Workflow = ".github/workflows/pr-post-event181-coverage-static-analysis-baseline-v1-self-hosted-validation.yml"
	coverageBaselineV1Command  = "cmd/modops-coverage-baseline/main.go"
	coverageBaselineV1Source   = "internal/coveragebaseline/model.go"
	coverageBaselineV1UnitTest = "internal/coveragebaseline/model_test.go"
	coverageBaselineV1GovTest  = "internal/projectgovernance/post_event181_coverage_static_analysis_baseline_v1_test.go"
	coverageBaselineV1Pred     = "config/post-event181-branch-evidence-retention-governance-v2-validation-receipt.json"
	coverageBaselineV1PredHash = "105B5E81796A0AD86B672D3DB66C81B3B32AF45A5A3378D444224A16623B9021"
)

var coverageBaselineV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var coverageBaselineV1LaneKeys = []string{
	"canonical_formatting", "clean_tree", "codeql_sarif", "coverage_baseline", "coverage_mode",
	"direct_tests_count", "duplicate_key_rejection", "event182_authorized", "exact_contract_top_level_fields",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized", "go_mod_verify",
	"go_vet", "legacy_3000_5000_scale_continuity", "no_direct_tests_count",
	"operational_capacity_consumption_authorized", "package_count", "predecessor_receipt_continuity",
	"production_merge_authorized", "public_release_authorized", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation", "source_promotion_authorized", "static_analysis_baseline", "strict_unknown_field_rejection",
	"test_only_count", "total_statements", "covered_statements", "command_delegates_to_internal_count",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181CoverageStaticAnalysisBaselineV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, coverageBaselineV1Contract)
	contract, err := coveragebaseline.DecodeContract(raw)
	if err != nil {
		t.Fatal(err)
	}
	var object map[string]any
	if err := json.Unmarshal(raw, &object); err != nil {
		t.Fatal(err)
	}
	if err := strictRepairExactKeys(object, jsonFieldNames(reflect.TypeOf(coveragebaseline.Contract{}))); err != nil {
		t.Fatal(err)
	}
	assertExactNestedKeys(t, object, "static_analysis", reflect.TypeOf(coveragebaseline.StaticAnalysis{}))
	assertExactNestedKeys(t, object, "summary", reflect.TypeOf(coveragebaseline.Summary{}))
	assertExactNestedKeys(t, object, "safety_boundary", reflect.TypeOf(coveragebaseline.SafetyBoundary{}))
	assertExactNestedKeys(t, object, "public_release_boundary", reflect.TypeOf(coveragebaseline.PublicReleaseBoundary{}))

	if contract.PredecessorReceiptPath != coverageBaselineV1Pred || contract.PredecessorReceiptSHA256 != coverageBaselineV1PredHash ||
		event176CapabilitySHA256(event176CapabilityReadFile(t, root, coverageBaselineV1Pred)) != coverageBaselineV1PredHash {
		t.Fatal("coverage baseline predecessor binding drifted")
	}
	if contract.WorkflowPath != coverageBaselineV1Workflow || contract.CommandPath != coverageBaselineV1Command ||
		contract.SourcePath != coverageBaselineV1Source || contract.UnitTestPath != coverageBaselineV1UnitTest ||
		contract.GovernanceTestPath != coverageBaselineV1GovTest {
		t.Fatal("coverage baseline path binding drifted")
	}

	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", coverageBaselineV1Pred))
	wfTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", coverageBaselineV1Workflow))
	if len(predTouches) != 1 || len(wfTouches) != 1 {
		t.Fatal("predecessor receipt or routing workflow introduction is not unique")
	}
	predCommit, routing := predTouches[0], wfTouches[0]
	if predCommit != "b704eeaa1f416f3da14d119f3618267b9cb20ad3" {
		t.Fatalf("unexpected predecessor receipt commit %s", predCommit)
	}
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predCommit {
		t.Fatal("coverage baseline routing is not a direct predecessor receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predCommit, routing)); len(delta) != 1 || delta[0] != coverageBaselineV1Workflow {
		t.Fatalf("coverage baseline routing is not workflow-only: %v", delta)
	}

	bindingRef := "HEAD"
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", coverageBaselineV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("coverage baseline receipt introduction is not unique")
	}
	if len(receiptTouches) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptTouches[0]))
		if len(parents) != 2 {
			t.Fatal("coverage baseline receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptTouches[0])); len(delta) != 1 || delta[0] != coverageBaselineV1Receipt {
			t.Fatalf("coverage baseline receipt is not receipt-only: %v", delta)
		}
		validateCoverageBaselineReceipt(t, root, receiptTouches[0], bindingRef)
	}
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implementationParents) != 2 || implementationParents[1] != routing {
		t.Fatal("coverage baseline implementation is not exactly one direct routing child")
	}
	wantDelta := []string{coverageBaselineV1Contract, coverageBaselineV1Command, coverageBaselineV1Source, coverageBaselineV1UnitTest, coverageBaselineV1GovTest}
	gotDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(wantDelta)
	sort.Strings(gotDelta)
	if !reflect.DeepEqual(gotDelta, wantDelta) {
		t.Fatalf("coverage baseline implementation delta = %v, want %v", gotDelta, wantDelta)
	}
	workflowTree := gitOutput(t, root, "rev-parse", routing+":.github/workflows")
	if gitOutput(t, root, "rev-parse", bindingRef+":.github/workflows") != workflowTree ||
		(len(receiptTouches) == 1 && gitOutput(t, root, "rev-parse", receiptTouches[0]+":.github/workflows") != workflowTree) {
		t.Fatal("workflow tree drifted after routing")
	}

	wantBound := []string{coverageBaselineV1Pred, coverageBaselineV1Workflow, coverageBaselineV1Command, coverageBaselineV1Source, coverageBaselineV1UnitTest, coverageBaselineV1GovTest}
	boundKeys := make([]string, 0, len(contract.BoundFileSHA256))
	for path := range contract.BoundFileSHA256 {
		boundKeys = append(boundKeys, path)
	}
	sort.Strings(wantBound)
	sort.Strings(boundKeys)
	if !reflect.DeepEqual(boundKeys, wantBound) {
		t.Fatalf("bound paths = %v, want %v", boundKeys, wantBound)
	}
	for _, path := range wantBound {
		if event176CapabilitySHA256(event176CapabilityReadFile(t, root, path)) != contract.BoundFileSHA256[path] {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
}

func TestPostEvent181CoverageStaticAnalysisBaselineV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, coverageBaselineV1Contract)
	duplicate := []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"duplicate","schema_version":`, 1))
	if _, err := coveragebaseline.DecodeContract(duplicate); err == nil {
		t.Fatal("case-fold-equivalent contract key was accepted")
	}
	unknown := []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1))
	if _, err := coveragebaseline.DecodeContract(unknown); err == nil {
		t.Fatal("unknown contract field was accepted")
	}
}

func validateCoverageBaselineReceipt(t *testing.T, root, receiptCommit, implementationCommit string) {
	t.Helper()
	raw := event176CapabilityReadFile(t, root, coverageBaselineV1Receipt)
	receipt := postEvent181BranchRetentionV2StrictObject(t, raw, coverageBaselineV1ReceiptKeys)
	if event176NonOverlapString(t, receipt, "schema_version") != "modops.post-event181-coverage-static-analysis-baseline-validation-receipt.v1" ||
		event176NonOverlapString(t, receipt, "scope") != coveragebaseline.Scope ||
		event176NonOverlapString(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, receipt, "development_only") || !event176NonOverlapBool(t, receipt, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, receipt, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, receipt, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("coverage baseline receipt sequencing drifted")
	}
	for _, key := range []string{"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if event176NonOverlapBool(t, receipt, key) {
			t.Fatalf("coverage baseline receipt widened authority: %s", key)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, coverageBaselineV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{"exact_head_checkout", "scheme_b_isolation", "predecessor_receipt_continuity", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "coverage_baseline", "static_analysis_baseline", "go_vet", "legacy_3000_5000_scale_continuity", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "codeql_sarif", "duplicate_key_rejection", "strict_unknown_field_rejection", "exact_contract_top_level_fields", "exact_receipt_top_level_fields", "exact_validation_lanes", "exact_safety_boundary", "clean_tree"} {
		if event176NonOverlapString(t, lanes, key) != "PASS" {
			t.Fatalf("coverage baseline lane did not pass: %s", key)
		}
	}
	if event176NonOverlapString(t, lanes, "coverage_mode") != "set" || event176NonOverlapString(t, lanes, "windows_race") == "PASS" ||
		event176NonOverlapBool(t, lanes, "windows_race_pass_claimed") || event176NonOverlapBool(t, lanes, "event182_authorized") ||
		event176NonOverlapBool(t, lanes, "game_or_mo2_access_authorized") || event176NonOverlapBool(t, lanes, "operational_capacity_consumption_authorized") ||
		event176NonOverlapBool(t, lanes, "runtime_execution_capture_or_mutation_authority_granted") || event176NonOverlapBool(t, lanes, "production_merge_authorized") ||
		event176NonOverlapBool(t, lanes, "public_release_authorized") || event176NonOverlapBool(t, lanes, "source_promotion_authorized") {
		t.Fatal("coverage baseline receipt lane boundary drifted")
	}
	implementationHashes := strictRepairMap(receipt, "implementation_file_sha256")
	wantImplementation := []string{coverageBaselineV1Contract, coverageBaselineV1Command, coverageBaselineV1Source, coverageBaselineV1UnitTest, coverageBaselineV1GovTest}
	if err := strictRepairExactKeys(implementationHashes, wantImplementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantImplementation {
		if event176NonOverlapString(t, implementationHashes, path) != event176CapabilitySHA256([]byte(gitOutput(t, root, "show", implementationCommit+":"+path)+"\n")) {
			// gitOutput trims terminal newlines, so fall back to the checked-out immutable bytes.
			if event176NonOverlapString(t, implementationHashes, path) != event176CapabilitySHA256(event176CapabilityReadFile(t, root, path)) {
				t.Fatalf("receipt implementation hash drifted: %s", path)
			}
		}
	}
	if receiptCommit == implementationCommit {
		t.Fatal("receipt commit cannot validate itself")
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
}

func jsonFieldNames(typ reflect.Type) []string {
	fields := make([]string, 0, typ.NumField())
	for i := 0; i < typ.NumField(); i++ {
		fields = append(fields, strings.Split(typ.Field(i).Tag.Get("json"), ",")[0])
	}
	sort.Strings(fields)
	return fields
}

func assertExactNestedKeys(t *testing.T, object map[string]any, key string, typ reflect.Type) {
	t.Helper()
	if err := strictRepairExactKeys(strictRepairMap(object, key), jsonFieldNames(typ)); err != nil {
		t.Fatal(err)
	}
}

func TestPostEvent181CoverageStaticAnalysisBaselineV1ReceiptAbsentDuringImplementation(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(coverageBaselineV1Receipt))); err != nil && !os.IsNotExist(err) {
		t.Fatal(err)
	}
}
