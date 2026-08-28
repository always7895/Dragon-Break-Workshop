package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestEvent169RuntimeOperationalExecutionPolicyChangeRequestContract(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	raw, err := os.ReadFile(filepath.Join(root, "config", "event169-runtime-operational-execution-policy-change-request-contract.json"))
	if err != nil {
		t.Fatal(err)
	}
	var contractObject map[string]json.RawMessage
	contractDecoder := json.NewDecoder(strings.NewReader(string(raw)))
	contractDecoder.DisallowUnknownFields()
	if err := contractDecoder.Decode(&contractObject); err != nil || requireJSONEOF(contractDecoder) != nil || !exactJSONKeys(contractObject, event169ContractFields) {
		t.Fatal("contract is not an exact strict schema")
	}
	var c struct {
		SchemaVersion                         string            `json:"schema_version"`
		Event                                 int               `json:"event"`
		ParentEvent                           int               `json:"parent_event"`
		Scope                                 string            `json:"scope"`
		DevelopmentOnly                       bool              `json:"development_only"`
		PlanningOnly                          bool              `json:"planning_only"`
		ProductionScopeIncluded               bool              `json:"production_scope_included"`
		ExactEvent168BlockadeReceiptBlob      string            `json:"exact_event168_blockade_receipt_blob"`
		ExactEvent168BlockadeReceiptBytes     int               `json:"exact_event168_blockade_receipt_bytes"`
		ExactEvent168BlockadeReceiptSHA256    string            `json:"exact_event168_blockade_receipt_sha256"`
		ExactEvent168BlockadeReceiptCommit    string            `json:"exact_event168_blockade_receipt_commit"`
		TrustedObservedClockAdmissionRequired bool              `json:"trusted_observed_clock_admission_required"`
		MaxAdmissionAgeSeconds                int64             `json:"max_admission_age_seconds"`
		MaxFutureClockSkewSeconds             int64             `json:"max_future_clock_skew_seconds"`
		CandidateNotAdmitted                  bool              `json:"request_candidate_is_not_admitted_by_builder"`
		AllocationBindings                    map[string]string `json:"allocation_bindings"`
		BoundFiles                            map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		Safety map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &c); err != nil {
		t.Fatal(err)
	}
	if c.SchemaVersion != "modops.event169-runtime-operational-execution-policy-change-request-contract.v1" || c.Event != 169 || c.ParentEvent != 168 || c.Scope != "DEVELOPMENT_ONLY_RUNTIME_OPERATIONAL_EXECUTION_POLICY_CHANGE_REQUEST" || !c.DevelopmentOnly || !c.PlanningOnly || c.ProductionScopeIncluded || c.ExactEvent168BlockadeReceiptBlob != "797057960261fb1e341bc770e6f935fb10b611d2" || c.ExactEvent168BlockadeReceiptBytes != 6277 || c.ExactEvent168BlockadeReceiptSHA256 != "4abcbb1eabd6bf438ad376dd9d59fa723cf6112eb3e63d5095dc6d56b5b93595" || c.ExactEvent168BlockadeReceiptCommit != "da1362f750411e70c9edca2c8df7fadbb1d05157" || !c.TrustedObservedClockAdmissionRequired || c.MaxAdmissionAgeSeconds != 30 || c.MaxFutureClockSkewSeconds != 5 || !c.CandidateNotAdmitted {
		t.Fatal("Event169 contract identity or canonical admission binding drifted")
	}
	expectedAllocation := map[string]string{"allocation_receipt_commit": "0cc59dc872e74bb7b87042be7e092019987a79a5", "registry_blob": "85e041e71466936147d08ec74dfd253ab49f1b78", "allocation_contract_blob": "449b00551d293fb304840b553b41e22f0ca64eb9", "allocation_policy_blob": "3bf2c5f8c6fadff42ce5ecf086f9e3479530e86a", "allocation_checkpoint_blob": "38a6c93cacdb67c5c961296c60ca9e8bc6afd6d2", "allocation_receipt_blob": "35c04701a751bd05b895dbc4c3391da29d351b8b", "allocation_governance_blob": "86683b5146deb5674c0ea79f81ff211906856928", "registry_test_blob": "8efcb2448c520cde0b0e9790a418508eda45c9ec", "allocation_workflow_blob": "94a43d7055e4ecc28868a36cb3b329ad6192405e", "hardening_receipt_commit": "766dee7016902986bbf5e048e5e8f6edc2e932b0", "hardening_receipt_blob": "5e0150e787105d2c95786f69aeb588a46a8c8d60", "hardening_workflow_blob": "51f0cfe9e9b57b966d108a1a76fc44cd31026349", "hardening_registry_test_blob": "56b855a6b53cfac1755a4ea5e54115c3ae93b2f0"}
	expectedAllocationPaths := map[string]string{"registry_blob": "config/project-event-registry.json", "allocation_contract_blob": "config/event169-allocation-governance-contract.json", "allocation_policy_blob": "config/event169-allocation-governance-policy.json", "allocation_checkpoint_blob": "validation/checkpoints/event169-allocation-governance-v1.json", "allocation_receipt_blob": "config/event169-allocation-governance-validation-receipt.json", "allocation_governance_blob": "docs/PROJECT_GOVERNANCE.md", "registry_test_blob": "internal/projectgovernance/event_registry_test.go", "allocation_workflow_blob": ".github/workflows/pr-event169-allocation-governance-self-hosted-validation.yml"}
	if len(c.AllocationBindings) != len(expectedAllocation) {
		t.Fatal("allocation binding set drifted")
	}
	for key, want := range expectedAllocation {
		if c.AllocationBindings[key] != want {
			t.Fatalf("allocation binding %s drifted", key)
		}
		if path, ok := expectedAllocationPaths[key]; ok {
			out, err := exec.Command("git", "-C", root, "rev-parse", "0cc59dc872e74bb7b87042be7e092019987a79a5:"+path).CombinedOutput()
			if err != nil || strings.TrimSpace(string(out)) != want {
				t.Fatalf("allocation ancestor binding %s drifted", key)
			}
		}
	}
	for key, path := range map[string]string{
		"hardening_receipt_blob":       "config/event169-allocation-receipt-descendant-hardening-v1-validation-receipt.json",
		"hardening_workflow_blob":      ".github/workflows/pr-event169-allocation-receipt-descendant-hardening-self-hosted-validation.yml",
		"hardening_registry_test_blob": "internal/projectgovernance/event_registry_test.go",
	} {
		revision := "766dee7016902986bbf5e048e5e8f6edc2e932b0"
		if key == "hardening_registry_test_blob" {
			revision = "824a60c2054f16a51710efe8a1c08746e7a2109e"
		}
		out, err := exec.Command("git", "-C", root, "rev-parse", revision+":"+path).CombinedOutput()
		if err != nil || strings.TrimSpace(string(out)) != expectedAllocation[key] {
			t.Fatalf("accepted hardening binding %s drifted", key)
		}
	}
	if len(c.BoundFiles) != 10 {
		t.Fatal("bound-file set drifted")
	}
	for path, binding := range c.BoundFiles {
		out, err := exec.Command("git", "-C", root, "hash-object", "--", filepath.ToSlash(path)).CombinedOutput()
		if err != nil || strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("bound file %s drifted: %v", path, err)
		}
	}
	expectedSafety := map[string]bool{"game_mo2_filesystem_read_authorized": false, "filesystem_write_authorized": false, "provider_calls_authorized": false, "network_calls_authorized": false, "installation_authorized": false, "runtime_action_authorized": false, "cloud_automatic_invocation": false, "source_promotion_to_main_authorized": false, "production_merge_authorized": false}
	if len(c.Safety) != len(expectedSafety) {
		t.Fatal("contract safety field set drifted")
	}
	for key, opened := range c.Safety {
		if _, ok := expectedSafety[key]; !ok {
			t.Fatalf("unexpected contract safety field %s", key)
		}
		if opened {
			t.Fatalf("safety boundary %s opened", key)
		}
	}
}

func TestEvent169PolicyAndCheckpointArtifactsAreExact(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	for _, artifact := range []struct {
		path     string
		expected []string
	}{
		{"config/event169-runtime-operational-execution-policy-change-request-policy.json", []string{"schema_version", "event", "parent_event", "scope", "standing_event90_development_only_policy_applied", "request_scope", "max_request_ttl_seconds", "max_admission_age_seconds", "max_future_clock_skew_seconds", "trusted_observed_clock_admission_required", "request_candidate_is_not_admitted_by_builder", "exact_event168_blockade_binding_required", "upstream_authorization_freshness_may_be_extended", "independent_runtime_execution_policy_decision_required", "fresh_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_required", "separate_runtime_operational_execution_gate_required", "policy_change_granted_by_this_gate", "runtime_operational_execution_authorized_by_this_gate", "runtime_operational_execution_performed_by_this_gate", "operational_capacity_consumption_authorized_by_this_gate", "installation_authorized", "runtime_action_authorized", "filesystem_observation_authorized", "filesystem_mutation_authorized", "deletion_authorized", "production_scope_included", "cloud_automatic_invocation", "public_snapshot_authorized"}},
		{"validation/checkpoints/event169-runtime-operational-execution-policy-change-request-v1.json", []string{"schema_version", "event", "parent_event", "name", "scope", "required_predecessor", "required_result", "standing_event90_development_only_policy_applied", "requires_exact_event168_blockade_binding", "requires_exact_event168_blockade_receipt_bytes", "requires_trusted_observed_clock_admission", "request_candidate_is_not_admitted_by_builder", "requires_independent_policy_decision", "requires_fresh_runtime_use_authorization", "requires_independent_runtime_use_authorization_review", "requires_separate_runtime_operational_execution_gate", "runtime_operational_execution_authorized", "runtime_operational_execution_performed", "filesystem_observation_authorized", "filesystem_mutation_authorized", "runtime_action_authorized", "installation_authorized", "formal_profile_write_authorized", "mod_activation_authorized", "loot_execution_authorized", "load_order_apply_authorized", "cloud_automatic_invocation", "source_promotion_to_main_authorized", "production_merge_authorized", "public_snapshot_authorized", "privacy_gate", "clean_export_without_inherited_git_history_required_before_public_snapshot"}},
	} {
		raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(artifact.path)))
		if err != nil {
			t.Fatal(err)
		}
		var object map[string]json.RawMessage
		decoder := json.NewDecoder(strings.NewReader(string(raw)))
		decoder.DisallowUnknownFields()
		if err := decoder.Decode(&object); err != nil || requireJSONEOF(decoder) != nil || !exactJSONKeys(object, artifact.expected) {
			t.Fatalf("artifact %s is not a strict exact schema", artifact.path)
		}
		if string(object["event"]) != "169" || string(object["parent_event"]) != "168" {
			t.Fatalf("artifact %s identity drifted", artifact.path)
		}
		if artifact.path[0] == 'c' && string(object["production_scope_included"]) != "false" {
			t.Fatalf("policy production boundary drifted")
		}
		if artifact.path[0] == 'v' && (string(object["runtime_operational_execution_authorized"]) != "false" || string(object["installation_authorized"]) != "false") {
			t.Fatalf("checkpoint safety boundary drifted")
		}
	}
}

var event169ContractFields = []string{"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included", "validated_event168_blockade_receipt_required", "exact_event168_blockade_receipt_blob", "exact_event168_blockade_receipt_bytes", "exact_event168_blockade_receipt_sha256", "exact_event168_blockade_receipt_commit", "trusted_observed_clock_admission_required", "max_admission_age_seconds", "max_future_clock_skew_seconds", "request_candidate_is_not_admitted_by_builder", "runtime_operational_execution_authorized_by_gate", "runtime_operational_execution_performed_by_gate", "capacity_usable_for_installation", "production_capacity_authorized", "filesystem_mutation_authorized_by_gate", "runtime_action_authorized_by_gate", "validation_receipt_path", "validation_receipt_required_only_after_implementation_validation", "non_self_validating_receipt_required", "receipt_containing_head_requires_independent_revalidation", "required_package", "required_tests", "allocation_bindings", "bound_files", "safety_boundary"}
