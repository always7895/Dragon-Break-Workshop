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

func TestEvent171RuntimeOperationalExecutionPolicyDecisionOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptPath := "config/event171-runtime-operational-execution-policy-decision-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	var receipt struct {
		SchemaVersion       string `json:"schema_version"`
		Scope               string `json:"scope"`
		DevelopmentOnly     bool   `json:"development_only"`
		PlanningOnly        bool   `json:"planning_only"`
		Production          bool   `json:"production_scope_included"`
		Status              string `json:"status"`
		NonSelf             bool   `json:"non_self_validating_receipt"`
		ImplementationFirst bool   `json:"implementation_validation_completed_before_receipt_creation"`
		SelfValidates       bool   `json:"receipt_commit_validates_itself"`
		Revalidation        bool   `json:"receipt_containing_head_requires_independent_revalidation"`
		ImplementationHead  string `json:"implementation_validation_head"`
		ImplementationTree  string `json:"implementation_validation_tree_sha"`
		RoutingHead         string `json:"routing_base_head"`
		WorkflowTree        string `json:"workflow_tree_sha"`
		WorkflowBlob        string `json:"workflow_git_blob_sha"`
		AllocationReceipt   string `json:"canonical_allocation_receipt_sha"`
		AllocationTree      string `json:"canonical_allocation_receipt_tree_sha"`
		AllocationParent    string `json:"canonical_allocation_receipt_parent_sha"`
		AllocationRouting   string `json:"canonical_allocation_routing_sha"`
		AllocationPath      string `json:"canonical_allocation_receipt_path"`
		AllocationBlob      string `json:"canonical_allocation_receipt_blob_sha"`
		AllocationBytes     int    `json:"canonical_allocation_receipt_bytes"`
		AllocationSHA256    string `json:"canonical_allocation_receipt_sha256"`
		Run                 struct {
			WorkflowRunID int64  `json:"workflow_run_id"`
			ExactJobID    int64  `json:"exact_head_job_id"`
			WindowsJobID  int64  `json:"reproducible_windows_and_hardware_job_id"`
			CodeQLJobID   int64  `json:"codeql_self_hosted_job_id"`
			AllJobs       string `json:"all_required_jobs"`
		} `json:"implementation_validation_run"`
		Lanes      map[string]any `json:"validation_lanes"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		ReceiptBinding struct {
			ReceiptPath string `json:"receipt_path"`
			NoSelf      bool   `json:"receipt_not_self_bound"`
			PreReceipt  bool   `json:"bound_to_pre_receipt_implementation"`
			Revalidate  bool   `json:"independent_receipt_head_revalidation_required"`
		} `json:"receipt_binding"`
		Public map[string]any `json:"public_release_boundary"`
		Safety map[string]any `json:"safety_boundary"`
	}
	if err := preflightEvent169ReceiptJSON(raw); err != nil {
		t.Fatalf("reject duplicate Event171 receipt keys: %v", err)
	}
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&receipt); err != nil {
		t.Fatalf("decode Event171 receipt: %v", err)
	}
	if err := requireJSONEOF(decoder); err != nil {
		t.Fatalf("Event171 receipt trailing data: %v", err)
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	sha256Lower := regexp.MustCompile(`^[0-9a-f]{64}$`)
	if receipt.SchemaVersion != "modops.event171-runtime-operational-execution-policy-decision-validation-receipt.v1" || receipt.Scope != "DEVELOPMENT_ONLY_RUNTIME_OPERATIONAL_EXECUTION_POLICY_DECISION" || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.Production || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelf || !receipt.ImplementationFirst || receipt.SelfValidates || !receipt.Revalidation || !sha40.MatchString(receipt.ImplementationHead) || !sha40.MatchString(receipt.ImplementationTree) || !sha40.MatchString(receipt.RoutingHead) || !sha40.MatchString(receipt.WorkflowTree) || !sha40.MatchString(receipt.WorkflowBlob) || !sha40.MatchString(receipt.AllocationReceipt) || !sha40.MatchString(receipt.AllocationTree) || !sha40.MatchString(receipt.AllocationParent) || !sha40.MatchString(receipt.AllocationRouting) || !sha40.MatchString(receipt.AllocationBlob) || !sha256Lower.MatchString(receipt.AllocationSHA256) {
		t.Fatal("Event171 receipt governance invalid")
	}
	if receipt.Run.WorkflowRunID <= 0 || receipt.Run.ExactJobID <= 0 || receipt.Run.WindowsJobID <= 0 || receipt.Run.CodeQLJobID <= 0 || receipt.Run.AllJobs != "PASS" {
		t.Fatal("Event171 receipt run evidence invalid")
	}
	for _, key := range []string{"exact_head_checkout", "scheme_b_isolation", "event171_machine_allocation_continuity", "event170_review_receipt_continuity", "canonical_formatting", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event171_policy_decision_semantics", "event170_receipt_descendant_continuity", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if value, ok := receipt.Lanes[key].(string); !ok || value != "PASS" {
			t.Fatalf("Event171 receipt lane %s invalid", key)
		}
	}
	if value, ok := receipt.Lanes["windows_race"].(string); !ok || value != "DEFERRED_NO_GCC" {
		t.Fatal("Event171 receipt Windows race status invalid")
	}
	if value, ok := receipt.Lanes["windows_race_tests_executed"].(bool); !ok || value {
		t.Fatal("Event171 receipt race execution claim invalid")
	}
	if value, ok := receipt.Lanes["windows_race_pass_claimed"].(bool); !ok || value {
		t.Fatal("Event171 receipt race PASS claim invalid")
	}
	expectedLaneKeys := []string{"exact_head_checkout", "scheme_b_isolation", "event171_machine_allocation_continuity", "event170_review_receipt_continuity", "canonical_formatting", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event171_policy_decision_semantics", "event170_receipt_descendant_continuity", "legacy_3000_5000_scale_continuity", "go_vet", "windows_race", "windows_race_tests_executed", "windows_race_pass_claimed", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"}
	if len(receipt.Lanes) != len(expectedLaneKeys) {
		t.Fatal("Event171 receipt validation-lane cardinality mismatch")
	}
	for _, key := range expectedLaneKeys {
		if _, ok := receipt.Lanes[key]; !ok {
			t.Fatalf("Event171 receipt validation-lane schema missing %s", key)
		}
	}
	if receipt.ReceiptBinding.ReceiptPath != receiptPath || !receipt.ReceiptBinding.NoSelf || !receipt.ReceiptBinding.PreReceipt || !receipt.ReceiptBinding.Revalidate {
		t.Fatal("Event171 receipt binding governance invalid")
	}
	if _, ok := receipt.BoundFiles[receiptPath]; ok || len(receipt.BoundFiles) != 17 {
		t.Fatal("Event171 receipt bound-file coverage or self-binding invalid")
	}
	git := func(args ...string) string {
		out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("git %s: %v\n%s", strings.Join(args, " "), err, out)
		}
		return strings.TrimSpace(string(out))
	}
	touching := strings.Fields(git("log", "--format=%H", "--", receiptPath))
	if len(touching) != 1 {
		t.Fatal("Event171 receipt must have one immutable introduction")
	}
	receiptCommit := touching[0]
	parents := strings.Fields(git("rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != receipt.ImplementationHead {
		t.Fatal("Event171 receipt parent is not implementation head")
	}
	changed := strings.Fields(git("diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationHead, receiptCommit))
	if len(changed) != 1 || filepath.ToSlash(changed[0]) != receiptPath {
		t.Fatal("Event171 receipt commit is not receipt-only")
	}
	git("merge-base", "--is-ancestor", receipt.RoutingHead, receiptCommit)
	git("merge-base", "--is-ancestor", receiptCommit, "HEAD")
	if git("rev-parse", receipt.ImplementationHead+"^{tree}") != receipt.ImplementationTree || git("rev-parse", receipt.ImplementationHead+"^") != receipt.RoutingHead ||
		git("rev-parse", receipt.RoutingHead+"^") != receipt.AllocationReceipt || git("rev-parse", receipt.AllocationReceipt+"^{tree}") != receipt.AllocationTree ||
		git("rev-parse", receipt.AllocationReceipt+"^") != receipt.AllocationParent || git("rev-parse", receipt.AllocationParent+"^") != receipt.AllocationRouting ||
		git("rev-parse", receipt.AllocationReceipt+":"+receipt.AllocationPath) != receipt.AllocationBlob {
		t.Fatal("Event171 receipt allocation ancestry or blob binding drifted")
	}
	if git("rev-parse", receipt.ImplementationHead+":.github/workflows") != receipt.WorkflowTree || git("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTree || git("rev-parse", receipt.RoutingHead+":.github/workflows/pr-event171-runtime-operational-execution-policy-decision-self-hosted-validation.yml") != receipt.WorkflowBlob {
		t.Fatal("Event171 receipt workflow tree binding drifted")
	}
	implementationChanged := strings.Fields(git("diff-tree", "--no-commit-id", "--name-only", "-r", receipt.RoutingHead, receipt.ImplementationHead))
	expectedImplementationChanged := map[string]bool{
		"config/event171-runtime-operational-execution-policy-decision-contract.json":           true,
		"config/event171-runtime-operational-execution-policy-decision-policy.json":             true,
		"internal/retentionplan/runtime_operational_execution_policy_decision.go":               true,
		"internal/retentionplan/runtime_operational_execution_policy_decision_contract_test.go": true,
		"internal/retentionplan/runtime_operational_execution_policy_decision_receipt_test.go":  true,
		"internal/retentionplan/runtime_operational_execution_policy_decision_test.go":          true,
		"validation/checkpoints/event171-runtime-operational-execution-policy-decision-v1.json": true,
	}
	if len(implementationChanged) != len(expectedImplementationChanged) {
		t.Fatal("Event171 implementation changed-path cardinality mismatch")
	}
	for _, path := range implementationChanged {
		if !expectedImplementationChanged[filepath.ToSlash(path)] {
			t.Fatalf("Event171 implementation contains unbound path %s", path)
		}
	}
	allocationRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receipt.AllocationPath)))
	if err != nil {
		t.Fatalf("read Event171 allocation receipt: %v", err)
	}
	allocationSum := sha256.Sum256(allocationRaw)
	if receipt.AllocationBytes != len(allocationRaw) || receipt.AllocationBytes != 5111 || fmt.Sprintf("%x", allocationSum) != receipt.AllocationSHA256 {
		t.Fatal("Event171 receipt allocation byte binding drifted")
	}
	for path, binding := range receipt.BoundFiles {
		if !sha40.MatchString(binding.GitBlobSHA) || git("rev-parse", receipt.ImplementationHead+":"+path) != binding.GitBlobSHA {
			t.Fatalf("Event171 receipt bound blob mismatch: %s", path)
		}
	}
	if receipt.Public["public_snapshot_authorized"] != false || receipt.Public["clean_export_without_inherited_git_history_required_before_future_public_snapshot"] != true || receipt.Public["required_privacy_check"] != "scripts/check_public_privacy.py" || receipt.Public["privacy_or_secret_finding_fails_closed"] != true {
		t.Fatal("Event171 receipt public-release boundary invalid")
	}
	expectedPublicKeys := []string{"public_snapshot_authorized", "clean_export_without_inherited_git_history_required_before_future_public_snapshot", "required_privacy_check", "privacy_or_secret_finding_fails_closed", "development_repository_identity_allowed_in_public_facing_output", "development_commit_identity_allowed_in_public_facing_output", "local_absolute_path_allowed_in_public_facing_output", "profile_name_allowed_in_public_facing_output", "os_account_name_allowed_in_public_facing_output", "installation_identity_allowed_in_public_facing_output", "workflow_job_check_artifact_identity_allowed_in_public_facing_output"}
	if len(receipt.Public) != len(expectedPublicKeys) {
		t.Fatal("Event171 receipt public-release schema cardinality mismatch")
	}
	for _, key := range expectedPublicKeys {
		if _, ok := receipt.Public[key]; !ok {
			t.Fatalf("Event171 receipt public-release schema missing %s", key)
		}
	}
	expectedSafetyKeys := []string{"game_mo2_filesystem_read_authorized", "filesystem_write_authorized", "provider_calls_authorized", "network_calls_authorized", "process_termination_authorized", "installation_authorized", "formal_profile_write_authorized", "mod_activation_authorized", "loot_execution_authorized", "load_order_apply_authorized", "patch_generation_authorized", "runtime_action_authorized", "runtime_supervisor_integration_authorized", "runtime_operational_execution_authorized", "operational_capacity_consumption_authorized", "cloud_automatic_invocation", "source_promotion_to_main_authorized", "production_merge_authorized", "public_snapshot_authorized", "automatic_mod_deletion_authorized", "automatic_replacement_authorized"}
	if len(receipt.Safety) != len(expectedSafetyKeys) {
		t.Fatal("Event171 receipt safety schema cardinality mismatch")
	}
	for _, key := range expectedSafetyKeys {
		if _, ok := receipt.Safety[key]; !ok {
			t.Fatalf("Event171 receipt safety schema missing %s", key)
		}
	}
	for name, value := range receipt.Safety {
		opened, ok := value.(bool)
		if !ok || opened {
			t.Fatalf("Event171 receipt opens safety boundary %s", name)
		}
	}
}
