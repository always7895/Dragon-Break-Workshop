package retentionplan

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

type event169ReceiptStrict struct {
	SchemaVersion                                          string          `json:"schema_version"`
	Event                                                  int             `json:"event"`
	ParentEvent                                            int             `json:"parent_event"`
	Scope                                                  string          `json:"scope"`
	DevelopmentOnly                                        bool            `json:"development_only"`
	PlanningOnly                                           bool            `json:"planning_only"`
	ProductionScopeIncluded                                bool            `json:"production_scope_included"`
	Status                                                 string          `json:"status"`
	NonSelfValidatingReceipt                               bool            `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool            `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool            `json:"receipt_commit_validates_itself"`
	ReceiptContainingHeadRequiresIndependentRevalidation   bool            `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationValidationHead                           string          `json:"implementation_validation_head"`
	ImplementationTreeSHA                                  string          `json:"implementation_tree_sha"`
	RoutingBaseHead                                        string          `json:"routing_base_head"`
	WorkflowTreeSHA                                        string          `json:"workflow_tree_sha"`
	ImplementationValidationRun                            json.RawMessage `json:"implementation_validation_run"`
	ValidationLanes                                        json.RawMessage `json:"validation_lanes"`
	RuntimeOperationalExecutionPolicyChangeRequest         json.RawMessage `json:"runtime_operational_execution_policy_change_request"`
	AllocationEvidence                                     json.RawMessage `json:"allocation_evidence"`
	BoundFiles                                             json.RawMessage `json:"bound_files"`
	ReceiptBinding                                         json.RawMessage `json:"receipt_binding"`
	PublicReleaseBoundary                                  json.RawMessage `json:"public_release_boundary"`
	SafetyBoundary                                         json.RawMessage `json:"safety_boundary"`
}

func exactAnyJSONKeys(object map[string]any, expected []string) bool {
	if len(object) != len(expected) {
		return false
	}
	for _, key := range expected {
		if _, ok := object[key]; !ok {
			return false
		}
	}
	return true
}

func TestEvent169RuntimeOperationalExecutionPolicyChangeRequestOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptPath := "config/event169-runtime-operational-execution-policy-change-request-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptPath)))
	if os.IsNotExist(err) {
		out, gitErr := exec.Command("git", "-C", root, "rev-parse", "HEAD^").CombinedOutput()
		if gitErr != nil || strings.TrimSpace(string(out)) != "556a157c43d7950f5749beb93b701cbe98ed59e3" {
			t.Fatal("Event169 receipt may be absent only at the direct implementation head")
		}
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	if err := preflightEvent169ReceiptJSON(raw); err != nil {
		t.Fatalf("Event169 receipt JSON duplicate-key preflight failed: %v", err)
	}
	var strict event169ReceiptStrict
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&strict); err != nil {
		t.Fatal(err)
	}
	if err := requireJSONEOF(decoder); err != nil {
		t.Fatal(err)
	}
	var r map[string]any
	if err := json.Unmarshal(raw, &r); err != nil {
		t.Fatal(err)
	}
	if !exactAnyJSONKeys(r, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included", "status",
		"non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
		"implementation_validation_head", "implementation_tree_sha", "routing_base_head", "workflow_tree_sha", "implementation_validation_run", "validation_lanes",
		"runtime_operational_execution_policy_change_request", "allocation_evidence", "bound_files", "receipt_binding", "public_release_boundary", "safety_boundary",
	}) {
		t.Fatal("Event169 receipt top-level key set is not exact")
	}
	str := func(m map[string]any, key string) string {
		v, ok := m[key].(string)
		if !ok {
			t.Fatalf("Event169 receipt field %s is not a string", key)
		}
		return v
	}
	boolean := func(m map[string]any, key string) bool {
		v, ok := m[key].(bool)
		if !ok {
			t.Fatalf("Event169 receipt field %s is not a bool", key)
		}
		return v
	}
	object := func(m map[string]any, key string) map[string]any {
		v, ok := m[key].(map[string]any)
		if !ok {
			t.Fatalf("Event169 receipt field %s is not an object", key)
		}
		return v
	}
	number := func(m map[string]any, key string) int64 {
		v, ok := m[key].(float64)
		if !ok || v <= 0 || v != float64(int64(v)) {
			t.Fatalf("Event169 receipt field %s is not a positive integer", key)
		}
		return int64(v)
	}
	if str(r, "schema_version") != "modops.event169-runtime-operational-execution-policy-change-request-validation-receipt.v1" || number(r, "event") != 169 || number(r, "parent_event") != 168 || str(r, "scope") != "DEVELOPMENT_ONLY_RUNTIME_OPERATIONAL_EXECUTION_POLICY_CHANGE_REQUEST" {
		t.Fatal("unexpected Event169 receipt identity")
	}
	if !boolean(r, "development_only") || !boolean(r, "planning_only") || boolean(r, "production_scope_included") || str(r, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !boolean(r, "non_self_validating_receipt") || !boolean(r, "implementation_validation_completed_before_receipt_creation") || boolean(r, "receipt_commit_validates_itself") || !boolean(r, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event169 receipt governance boundary mismatch")
	}
	allocation := object(r, "allocation_evidence")
	if !exactAnyJSONKeys(allocation, []string{"allocation_receipt_sha", "registry_blob", "allocation_contract_blob", "allocation_policy_blob", "allocation_checkpoint_blob", "allocation_receipt_blob", "allocation_governance_blob", "registry_test_blob", "allocation_workflow_blob", "hardening_receipt_sha", "hardening_receipt_blob", "hardening_workflow_blob", "hardening_registry_test_blob"}) {
		t.Fatal("Event169 receipt allocation evidence key set is not exact")
	}
	if str(allocation, "allocation_receipt_sha") != "0cc59dc872e74bb7b87042be7e092019987a79a5" || str(allocation, "registry_blob") != "85e041e71466936147d08ec74dfd253ab49f1b78" || str(allocation, "allocation_contract_blob") != "449b00551d293fb304840b553b41e22f0ca64eb9" || str(allocation, "allocation_policy_blob") != "3bf2c5f8c6fadff42ce5ecf086f9e3479530e86a" || str(allocation, "allocation_checkpoint_blob") != "38a6c93cacdb67c5c961296c60ca9e8bc6afd6d2" || str(allocation, "allocation_receipt_blob") != "35c04701a751bd05b895dbc4c3391da29d351b8b" || str(allocation, "allocation_governance_blob") != "86683b5146deb5674c0ea79f81ff211906856928" || str(allocation, "registry_test_blob") != "8efcb2448c520cde0b0e9790a418508eda45c9ec" || str(allocation, "allocation_workflow_blob") != "94a43d7055e4ecc28868a36cb3b329ad6192405e" || str(allocation, "hardening_receipt_sha") != "766dee7016902986bbf5e048e5e8f6edc2e932b0" || str(allocation, "hardening_receipt_blob") != "5e0150e787105d2c95786f69aeb588a46a8c8d60" || str(allocation, "hardening_workflow_blob") != "51f0cfe9e9b57b966d108a1a76fc44cd31026349" || str(allocation, "hardening_registry_test_blob") != "56b855a6b53cfac1755a4ea5e54115c3ae93b2f0" {
		t.Fatal("Event169 receipt allocation evidence mismatch")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	implementationHead := str(r, "implementation_validation_head")
	implementationTree := str(r, "implementation_tree_sha")
	routingBase := str(r, "routing_base_head")
	workflowTree := str(r, "workflow_tree_sha")
	for _, value := range []string{implementationHead, implementationTree, routingBase, workflowTree} {
		if !sha40.MatchString(value) {
			t.Fatal("Event169 receipt contains invalid Git identity")
		}
	}
	run := object(r, "implementation_validation_run")
	if !exactAnyJSONKeys(run, []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id", "all_required_jobs"}) {
		t.Fatal("Event169 receipt run key set is not exact")
	}
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		number(run, key)
	}
	if str(run, "all_required_jobs") != "PASS" {
		t.Fatal("Event169 receipt implementation validation is incomplete")
	}
	lanes := object(r, "validation_lanes")
	if !exactAnyJSONKeys(lanes, []string{
		"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event169_runtime_operational_execution_policy_change_request", "event168_receipt_descendant_continuity", "event167_receipt_descendant_continuity", "event166_receipt_descendant_continuity", "event168_continuity", "event167_continuity", "event166_continuity", "event165_continuity", "event164_continuity", "event163_continuity", "event162_continuity", "event161_continuity", "event160_continuity", "event159_continuity", "event158_continuity", "event157_continuity", "event156_continuity", "event155_continuity", "event154_continuity", "event153_continuity", "event152_continuity", "event151_continuity", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif", "windows_race", "windows_race_tests_executed", "windows_race_pass_claimed",
	}) {
		t.Fatal("Event169 receipt lane set is not exact")
	}
	for _, key := range []string{
		"exact_head_checkout",
		"scheme_b_isolation",
		"canonical_formatting",
		"full_repository_regression_without_receipt_test_skips",
		"utf8_secret_scan",
		"utf16_secret_scan",
		"event169_runtime_operational_execution_policy_change_request",
		"event168_receipt_descendant_continuity",
		"event167_receipt_descendant_continuity",
		"event166_receipt_descendant_continuity",
		"event168_continuity",
		"event167_continuity",
		"event166_continuity",
		"event165_continuity",
		"event164_continuity",
		"event163_continuity",
		"event162_continuity",
		"event161_continuity",
		"event160_continuity",
		"event159_continuity",
		"event158_continuity",
		"event157_continuity",
		"event156_continuity",
		"event155_continuity",
		"event154_continuity",
		"event153_continuity",
		"event152_continuity",
		"event151_continuity",
		"legacy_3000_5000_scale_continuity",
		"go_vet",
		"reproducible_windows_runtime_identity",
		"read_only_hardware_validation",
		"self_hosted_codeql_sarif",
	} {
		if str(lanes, key) != "PASS" {
			t.Fatalf("Event169 receipt lane %s is not PASS", key)
		}
	}
	if str(lanes, "windows_race") != "DEFERRED_NO_GCC" || boolean(lanes, "windows_race_tests_executed") || boolean(lanes, "windows_race_pass_claimed") {
		t.Fatal("Event169 receipt misstates Windows race evidence")
	}
	gate := object(r, "runtime_operational_execution_policy_change_request")
	if !exactAnyJSONKeys(gate, []string{
		"exact_event168_blockade_binding", "standing_event90_development_only_policy_applied", "explicit_runtime_execution_policy_decision_required", "fresh_runtime_use_authorization_still_required", "independent_runtime_execution_policy_decision_required", "independent_runtime_use_authorization_review_required", "separate_runtime_operational_execution_gate_required", "request_admissible_as_development_evidence", "upstream_authorization_freshness_extended", "policy_change_granted_by_gate", "runtime_operational_execution_authorized", "runtime_operational_execution_performed", "operational_capacity_consumed", "capacity_usable_for_installation", "runtime_capacity_claim_authorized", "production_capacity_authorized",
	}) {
		t.Fatal("Event169 receipt gate key set is not exact")
	}
	for _, key := range []string{
		"exact_event168_blockade_binding",
		"standing_event90_development_only_policy_applied",
		"explicit_runtime_execution_policy_decision_required",
		"fresh_runtime_use_authorization_still_required",
		"independent_runtime_execution_policy_decision_required",
		"independent_runtime_use_authorization_review_required",
		"separate_runtime_operational_execution_gate_required",
		"request_admissible_as_development_evidence",
	} {
		if !boolean(gate, key) {
			t.Fatalf("Event169 receipt request boundary missing %s", key)
		}
	}
	for _, key := range []string{
		"upstream_authorization_freshness_extended",
		"policy_change_granted_by_gate",
		"runtime_operational_execution_authorized",
		"runtime_operational_execution_performed",
		"operational_capacity_consumed",
		"capacity_usable_for_installation",
		"runtime_capacity_claim_authorized",
		"production_capacity_authorized",
	} {
		if boolean(gate, key) {
			t.Fatalf("Event169 receipt widens authority through %s", key)
		}
	}
	safety := object(r, "safety_boundary")
	if !exactAnyJSONKeys(safety, []string{"game_mo2_filesystem_read_authorized", "filesystem_write_authorized", "provider_calls_authorized", "network_calls_authorized", "process_termination_authorized", "installation_authorized", "formal_profile_write_authorized", "mod_activation_authorized", "loot_execution_authorized", "load_order_apply_authorized", "patch_generation_authorized", "runtime_action_authorized", "runtime_supervisor_integration_authorized", "runtime_operational_execution_authorized", "operational_capacity_consumption_authorized", "cloud_automatic_invocation", "source_promotion_to_main_authorized", "production_merge_authorized", "public_snapshot_authorized", "automatic_mod_deletion_authorized", "automatic_replacement_authorized"}) {
		t.Fatal("Event169 receipt safety key set is not exact")
	}
	for name, value := range safety {
		opened, ok := value.(bool)
		if !ok || opened {
			t.Fatalf("Event169 receipt safety boundary %s is invalid", name)
		}
	}
	bound := object(r, "bound_files")
	required := []string{
		"config/event169-runtime-operational-execution-policy-change-request-contract.json",
		".github/workflows/pr-event169-runtime-operational-execution-policy-change-request-self-hosted-validation.yml",
		"config/event169-runtime-operational-execution-policy-change-request-policy.json",
		"internal/retentionplan/runtime_operational_execution_policy_change_request.go",
		"internal/retentionplan/runtime_operational_execution_policy_change_request_test.go",
		"internal/retentionplan/runtime_operational_execution_policy_change_request_contract_test.go",
		"internal/retentionplan/runtime_operational_execution_policy_change_request_receipt_test.go",
		"validation/checkpoints/event169-runtime-operational-execution-policy-change-request-v1.json",
		"config/event168-runtime-operational-execution-blockade-validation-receipt.json",
		"config/event168-runtime-operational-execution-blockade-contract.json",
		"internal/retentionplan/runtime_operational_execution_blockade.go",
		"config/project-event-registry.json",
		"config/event169-allocation-governance-contract.json",
		"config/event169-allocation-governance-policy.json",
		"validation/checkpoints/event169-allocation-governance-v1.json",
		"config/event169-allocation-governance-validation-receipt.json",
		"config/event169-allocation-receipt-descendant-hardening-v1-validation-receipt.json",
		"docs/PROJECT_GOVERNANCE.md",
		"internal/projectgovernance/event_registry_test.go",
		".github/workflows/pr-event169-allocation-governance-self-hosted-validation.yml",
		".github/workflows/pr-event169-allocation-receipt-descendant-hardening-self-hosted-validation.yml",
	}
	if len(bound) != len(required) {
		t.Fatal("Event169 receipt bound-file coverage mismatch")
	}
	if _, ok := bound[receiptPath]; ok {
		t.Fatal("Event169 receipt may not bind itself")
	}
	gitText := func(args ...string) string {
		t.Helper()
		out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("git %s failed: %v", strings.Join(args, " "), err)
		}
		return strings.TrimSpace(string(out))
	}
	for _, path := range required {
		entry, ok := bound[path].(map[string]any)
		if !ok {
			t.Fatalf("Event169 receipt missing bound file %s", path)
		}
		if !exactAnyJSONKeys(entry, []string{"git_blob_sha"}) {
			t.Fatalf("Event169 receipt bound entry key set is not exact: %s", path)
		}
		blob := str(entry, "git_blob_sha")
		if !sha40.MatchString(blob) || filepath.IsAbs(path) || strings.Contains(path, "..") || strings.Contains(path, ":") {
			t.Fatalf("Event169 receipt has unsafe binding %s", path)
		}
		if gitText("rev-parse", implementationHead+":"+filepath.ToSlash(path)) != blob {
			t.Fatalf("Event169 receipt bound blob mismatch for %s", path)
		}
	}
	binding := object(r, "receipt_binding")
	if !exactAnyJSONKeys(binding, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"}) {
		t.Fatal("Event169 receipt binding key set is not exact")
	}
	if str(binding, "receipt_path") != receiptPath || !boolean(binding, "receipt_may_not_bind_itself") || !boolean(binding, "implementation_evidence_is_bound_to_pre_receipt_head") || !boolean(binding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event169 receipt binding policy mismatch")
	}
	public := object(r, "public_release_boundary")
	if !exactAnyJSONKeys(public, []string{"public_snapshot_authorized", "clean_export_without_inherited_git_history_required_before_future_public_snapshot", "required_privacy_check", "privacy_or_secret_finding_fails_closed"}) {
		t.Fatal("Event169 receipt public-release key set is not exact")
	}
	if boolean(public, "public_snapshot_authorized") || !boolean(public, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || str(public, "required_privacy_check") != "scripts/check_public_privacy.py" || !boolean(public, "privacy_or_secret_finding_fails_closed") {
		t.Fatal("Event169 receipt public-release boundary mismatch")
	}
	head := gitText("rev-parse", "HEAD")
	touching := strings.Fields(gitText("log", "--format=%H", "--", receiptPath))
	if len(touching) != 1 {
		t.Fatal("Event169 validation receipt must be introduced exactly once and remain immutable")
	}
	receiptCommit := touching[0]
	parents := strings.Fields(gitText("rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[0] != receiptCommit || parents[1] != implementationHead {
		t.Fatal("Event169 receipt commit lineage mismatch")
	}
	changed := strings.Fields(gitText("diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, receiptCommit))
	if len(changed) != 1 || filepath.ToSlash(changed[0]) != receiptPath {
		t.Fatal("Event169 receipt commit must change only the receipt")
	}
	if gitText("rev-parse", implementationHead+"^{tree}") != implementationTree || gitText("rev-parse", implementationHead+"^") != routingBase || gitText("rev-parse", routingBase+":.github/workflows") != workflowTree || gitText("rev-parse", implementationHead+":.github/workflows") != workflowTree || gitText("rev-parse", receiptCommit+":.github/workflows") != workflowTree {
		t.Fatal("Event169 receipt tree binding mismatch")
	}
	if gitText("rev-parse", head+":"+receiptPath) != gitText("rev-parse", receiptCommit+":"+receiptPath) {
		t.Fatal("Event169 validation receipt bytes changed after the receipt commit")
	}
	if err := exec.Command("git", "-C", root, "merge-base", "--is-ancestor", routingBase, receiptCommit).Run(); err != nil {
		t.Fatal(fmt.Errorf("Event169 receipt routing ancestry mismatch: %w", err))
	}
	if err := exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run(); err != nil {
		t.Fatal(fmt.Errorf("current head is not descended from immutable Event169 receipt: %w", err))
	}
}

func TestEvent169ReceiptStrictJSONRejectsDuplicateKeysAtEveryDepth(t *testing.T) {
	for name, raw := range map[string][]byte{
		"top-level receipt key": []byte(`{"schema_version":"v1","schema_version":"v1"}`),
		"nested receipt key":    []byte(`{"bound_files":{"a":{"git_blob_sha":"one","git_blob_sha":"two"}}}`),
	} {
		t.Run(name, func(t *testing.T) {
			if err := preflightEvent169ReceiptJSON(raw); err == nil {
				t.Fatal("accepted duplicate receipt JSON key")
			}
		})
	}
}
