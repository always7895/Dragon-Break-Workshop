package retentionplan

import (
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"testing"
)

func TestEvent172RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestContract(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	contractPath := "config/event172-runtime-operational-execution-fresh-runtime-use-authorization-request-contract.json"
	receiptPath := "config/event172-runtime-operational-execution-fresh-runtime-use-authorization-request-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(contractPath)))
	if err != nil {
		t.Fatal(err)
	}
	var c map[string]any
	if err := json.Unmarshal(raw, &c); err != nil {
		t.Fatal(err)
	}
	mustString := func(key, want string) {
		if got, ok := c[key].(string); !ok || got != want {
			t.Fatalf("Event172 contract %s mismatch", key)
		}
	}
	mustBool := func(key string, want bool) {
		if got, ok := c[key].(bool); !ok || got != want {
			t.Fatalf("Event172 contract %s mismatch", key)
		}
	}
	mustNumber := func(key string, want int) {
		if got, ok := c[key].(float64); !ok || got != float64(want) {
			t.Fatalf("Event172 contract %s mismatch", key)
		}
	}
	mustString("schema_version", "modops.event172-runtime-operational-execution-fresh-runtime-use-authorization-request-contract.v2")
	mustString("scope", "DEVELOPMENT_ONLY_RUNTIME_OPERATIONAL_EXECUTION_FRESH_RUNTIME_USE_AUTHORIZATION_REQUEST")
	mustString("validation_receipt_path", receiptPath)
	mustString("required_package", "./internal/retentionplan")
	mustString("validated_allocation_receipt_path", "config/event172-allocation-governance-v3-validation-receipt.json")
	mustNumber("event", 172)
	mustNumber("parent_event", 171)
	mustNumber("max_request_ttl_seconds", int(RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestMaxTTLSeconds))
	for _, key := range []string{"development_only", "planning_only", "validated_event172_machine_allocation_required", "validated_event171_policy_decision_receipt_required", "exact_event170_review_reconstruction_required", "exact_event171_policy_decision_reconstruction_required", "future_runtime_operational_execution_gate_eligibility_required", "fresh_external_runtime_use_authorization_required", "independent_runtime_use_authorization_review_required", "separate_runtime_use_authorization_admission_gate_required", "separate_runtime_operational_execution_gate_required", "standing_event90_development_only_policy_applied", "scheme_b_routing_isolation_required", "routing_head_workflow_tree_equality_required", "validation_head_routing_base_ancestry_required", "isolated_event172_delta_required", "validation_receipt_required_only_after_implementation_validation", "non_self_validating_receipt_required", "receipt_containing_head_requires_independent_revalidation"} {
		mustBool(key, true)
	}
	for _, key := range []string{"production_scope_included", "upstream_runtime_use_authorization_reusable", "runtime_operational_execution_authorized_by_gate", "runtime_operational_execution_performed_by_gate", "operational_capacity_consumption_authorized_by_gate", "capacity_usable_for_installation", "runtime_capacity_claim_authorized", "production_capacity_authorized", "filesystem_observation_authorized_by_gate", "filesystem_mutation_authorized_by_gate", "runtime_action_authorized_by_gate", "deletion_authorized_by_gate"} {
		mustBool(key, false)
	}

	required, ok := c["required_tests"].([]any)
	if !ok || len(required) != 5 {
		t.Fatal("Event172 required-test coverage mismatch")
	}
	wantTests := map[string]bool{
		"TestBuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestRecordsOnlyFreshAuthorizationRequest": true,
		"TestBuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestRejectsDriftedOrWidenedLineage":       true,
		"TestBuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestRejectsUnknownFieldsAndInvalidWindow": true,
		"TestEvent172RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestContract":                          true,
		"TestEvent172RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestOptionalReceiptStructure":          true,
	}
	for _, item := range required {
		name, ok := item.(string)
		if !ok || !wantTests[name] {
			t.Fatalf("Event172 unexpected required test %v", item)
		}
		delete(wantTests, name)
	}
	if len(wantTests) != 0 {
		t.Fatal("Event172 required tests incomplete")
	}

	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	git := func(args ...string) string {
		out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("git %s: %v\n%s", strings.Join(args, " "), err, out)
		}
		return strings.TrimSpace(string(out))
	}
	validationRef := "HEAD"
	if receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptPath))); err == nil {
		var r struct {
			ImplementationHead string `json:"implementation_validation_head"`
		}
		if json.Unmarshal(receiptRaw, &r) != nil || !sha40.MatchString(r.ImplementationHead) {
			t.Fatal("Event172 receipt implementation identity invalid")
		}
		touching := strings.Fields(git("log", "--format=%H", "--", receiptPath))
		if len(touching) != 1 {
			t.Fatal("Event172 receipt introduction is not unique")
		}
		git("merge-base", "--is-ancestor", touching[0], "HEAD")
		validationRef = r.ImplementationHead
	} else if !errors.Is(err, os.ErrNotExist) {
		t.Fatal(err)
	}

	bound, ok := c["bound_files"].(map[string]any)
	if !ok || len(bound) != 17 {
		t.Fatal("Event172 bound-file coverage mismatch")
	}
	expected := []string{
		".github/workflows/pr-event172-fresh-runtime-use-authorization-request-v2-self-hosted-validation.yml",
		"config/project-event-registry.json",
		"config/event172-allocation-governance-v3-contract.json",
		"config/event172-allocation-governance-v3-validation-receipt.json",
		"config/event171-runtime-operational-execution-policy-decision-contract.json",
		"config/event171-runtime-operational-execution-policy-decision-validation-receipt.json",
		"config/event170-runtime-operational-execution-policy-change-review-validation-receipt.json",
		"config/event169-runtime-operational-execution-policy-change-request-validation-receipt.json",
		"internal/retentionplan/runtime_operational_execution_policy_decision.go",
		"internal/retentionplan/runtime_operational_execution_policy_change_review.go",
		"internal/retentionplan/runtime_operational_execution_policy_change_request.go",
		"config/event172-runtime-operational-execution-fresh-runtime-use-authorization-request-policy.json",
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_request.go",
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_request_test.go",
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_request_contract_test.go",
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_request_receipt_test.go",
		"validation/checkpoints/event172-runtime-operational-execution-fresh-runtime-use-authorization-request-v1.json",
	}
	sort.Strings(expected)
	actual := make([]string, 0, len(bound))
	for path := range bound {
		actual = append(actual, path)
	}
	sort.Strings(actual)
	if strings.Join(actual, "\n") != strings.Join(expected, "\n") {
		t.Fatal("Event172 bound-file path set mismatch")
	}
	for path, rawBinding := range bound {
		binding, ok := rawBinding.(map[string]any)
		if !ok {
			t.Fatalf("Event172 bound file malformed: %s", path)
		}
		blob, blobOK := binding["git_blob_sha"].(string)
		clean := filepath.ToSlash(path)
		if !blobOK || path == "" || clean != path || filepath.IsAbs(filepath.FromSlash(clean)) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") || !sha40.MatchString(blob) || git("rev-parse", validationRef+":"+clean) != blob {
			t.Fatalf("Event172 bound file invalid: %s", path)
		}
	}

	public, ok := c["public_release_boundary"].(map[string]any)
	if !ok || public["public_snapshot_authorized"] != false || public["clean_export_without_inherited_git_history_required_before_future_public_snapshot"] != true || public["required_privacy_check"] != "scripts/check_public_privacy.py" || public["privacy_or_secret_finding_fails_closed"] != true || public["development_repository_identity_allowed_in_public_facing_output"] != false || public["development_commit_identity_allowed_in_public_facing_output"] != false || public["local_absolute_path_allowed_in_public_facing_output"] != false || public["profile_name_allowed_in_public_facing_output"] != false || public["os_account_name_allowed_in_public_facing_output"] != false || public["installation_identity_allowed_in_public_facing_output"] != false || public["workflow_job_check_artifact_identity_allowed_in_public_facing_output"] != false {
		t.Fatal("Event172 public release boundary invalid")
	}
	safety, ok := c["safety_boundary"].(map[string]any)
	if !ok {
		t.Fatal("Event172 safety boundary malformed")
	}
	for key, value := range safety {
		if opened, ok := value.(bool); !ok || opened {
			t.Fatalf("Event172 safety boundary opened: %s", key)
		}
	}
}
