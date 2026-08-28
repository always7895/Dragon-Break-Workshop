package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"testing"
)

func TestEvent167RuntimeUseCommitContract(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	raw, err := os.ReadFile(filepath.Join(root, "config", "event167-operational-capacity-runtime-use-commit-contract.json"))
	if err != nil {
		t.Fatal(err)
	}
	var c struct {
		SchemaVersion                   string   `json:"schema_version"`
		Event                           int      `json:"event"`
		ParentEvent                     int      `json:"parent_event"`
		DevelopmentOnly                 bool     `json:"development_only"`
		PlanningOnly                    bool     `json:"planning_only"`
		ProductionScopeIncluded         bool     `json:"production_scope_included"`
		ValidatedEvent166Receipt        bool     `json:"validated_event166_preflight_receipt_required"`
		ExactEvent166                   bool     `json:"exact_event166_preflight_reconstruction_required"`
		WindowRevalidation              bool     `json:"authorization_window_revalidation_required"`
		ExactCapacity                   bool     `json:"exact_bounded_capacity_binding_required"`
		CommitEvidence                  bool     `json:"runtime_use_commit_recording_as_development_evidence_allowed"`
		RuntimeUseAuthorized            bool     `json:"runtime_operational_use_authorized_by_gate"`
		RuntimeUsePerformed             bool     `json:"runtime_operational_use_performed_by_gate"`
		SeparateExecutionGate           bool     `json:"separate_runtime_operational_execution_gate_required"`
		CapacityUsableForInstallation   bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized  bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized    bool     `json:"production_capacity_authorized"`
		FilesystemObservationAuthorized bool     `json:"filesystem_observation_authorized_by_gate"`
		FilesystemMutationAuthorized    bool     `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorized         bool     `json:"runtime_action_authorized_by_gate"`
		DeletionAuthorized              bool     `json:"deletion_authorized_by_gate"`
		SchemeB                         bool     `json:"scheme_b_routing_isolation_required"`
		WorkflowCount                   int      `json:"exact_workflow_allowlist_size"`
		DedicatedValidators             int      `json:"dedicated_automatic_validator_count"`
		HistoricalValidators            int      `json:"protected_historical_validator_count"`
		ManualCompatibility             int      `json:"protected_manual_only_compatibility_workflow_count"`
		WorkflowTreeEqual               bool     `json:"routing_head_workflow_tree_equality_required"`
		RoutingAncestry                 bool     `json:"validation_head_routing_base_ancestry_required"`
		IsolatedDelta                   bool     `json:"isolated_event167_delta_required"`
		AutomaticPushProhibited         bool     `json:"automatic_push_prohibited"`
		AutomaticScheduleProhibited     bool     `json:"automatic_schedule_prohibited"`
		AutomaticPRTargetProhibited     bool     `json:"automatic_pull_request_target_prohibited"`
		ReceiptAfterValidation          bool     `json:"validation_receipt_required_only_after_implementation_validation"`
		NonSelfReceipt                  bool     `json:"non_self_validating_receipt_required"`
		ReceiptRevalidation             bool     `json:"receipt_containing_head_requires_independent_revalidation"`
		RequiredTests                   []string `json:"required_tests"`
		BoundFiles                      map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		PublicRelease struct {
			Authorized   bool   `json:"public_snapshot_authorized"`
			CleanExport  bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
			PrivacyCheck string `json:"required_privacy_check"`
			FailClosed   bool   `json:"privacy_or_secret_finding_fails_closed"`
		} `json:"public_release_boundary"`
		Safety map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &c); err != nil {
		t.Fatal(err)
	}
	if c.SchemaVersion != "modops.event167-operational-capacity-runtime-use-commit-contract.v1" || c.Event != 167 || c.ParentEvent != 166 || !c.DevelopmentOnly || !c.PlanningOnly || c.ProductionScopeIncluded {
		t.Fatal("Event167 contract identity/scope mismatch")
	}
	if !c.ValidatedEvent166Receipt || !c.ExactEvent166 || !c.WindowRevalidation || !c.ExactCapacity || !c.CommitEvidence || !c.SeparateExecutionGate {
		t.Fatal("Event167 fail-closed prerequisites incomplete")
	}
	if c.RuntimeUseAuthorized || c.RuntimeUsePerformed || c.CapacityUsableForInstallation || c.RuntimeCapacityClaimAuthorized || c.ProductionCapacityAuthorized || c.FilesystemObservationAuthorized || c.FilesystemMutationAuthorized || c.RuntimeActionAuthorized || c.DeletionAuthorized {
		t.Fatal("Event167 widens operational authority")
	}
	if !c.SchemeB || c.WorkflowCount != 22 || c.DedicatedValidators != 1 || c.HistoricalValidators != 17 || c.ManualCompatibility != 4 || !c.WorkflowTreeEqual || !c.RoutingAncestry || !c.IsolatedDelta || !c.AutomaticPushProhibited || !c.AutomaticScheduleProhibited || !c.AutomaticPRTargetProhibited || !c.ReceiptAfterValidation || !c.NonSelfReceipt || !c.ReceiptRevalidation {
		t.Fatal("Event167 routing/receipt governance mismatch")
	}
	if c.PublicRelease.Authorized || !c.PublicRelease.CleanExport || c.PublicRelease.PrivacyCheck != "scripts/check_public_privacy.py" || !c.PublicRelease.FailClosed {
		t.Fatal("Event167 public-release boundary mismatch")
	}
	for name, opened := range c.Safety {
		if opened {
			t.Fatalf("Event167 safety boundary opened: %s", name)
		}
	}
	requiredTests := map[string]bool{
		"TestBuildOperationalCapacityRuntimeUseCommitRecordsBoundedDecisionWithoutRuntimeUse":  false,
		"TestBuildOperationalCapacityRuntimeUseCommitRejectsExpiredOrDriftedPreflight":         false,
		"TestBuildOperationalCapacityRuntimeUseCommitRejectsUnknownFieldsAndAuthorityWidening": false,
		"TestEvent167RuntimeUseCommitContract":                                                 false,
		"TestEvent167RuntimeUseCommitOptionalReceiptStructure":                                 false,
	}
	if len(c.RequiredTests) != len(requiredTests) {
		t.Fatal("Event167 required-test coverage mismatch")
	}
	for _, name := range c.RequiredTests {
		seen, ok := requiredTests[name]
		if !ok || seen {
			t.Fatalf("unexpected/duplicate Event167 test %s", name)
		}
		requiredTests[name] = true
	}
	requiredFiles := []string{
		".github/workflows/pr-event167-operational-capacity-runtime-use-commit-self-hosted-validation.yml",
		"config/event167-operational-capacity-runtime-use-commit-policy.json",
		"internal/retentionplan/operational_capacity_runtime_use_commit.go",
		"internal/retentionplan/operational_capacity_runtime_use_commit_test.go",
		"internal/retentionplan/operational_capacity_runtime_use_commit_contract_test.go",
		"internal/retentionplan/operational_capacity_runtime_use_commit_receipt_test.go",
		"validation/checkpoints/event167-operational-capacity-runtime-use-commit-v1.json",
		"config/event166-operational-capacity-runtime-use-preflight-validation-receipt.json",
		"config/event166-operational-capacity-runtime-use-preflight-contract.json",
		"internal/retentionplan/operational_capacity_runtime_use_preflight.go",
		"internal/retentionplan/operational_capacity_runtime_use_preflight_test.go",
	}
	if len(c.BoundFiles) != len(requiredFiles) {
		t.Fatal("Event167 bound-file coverage mismatch")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for _, p := range requiredFiles {
		b, ok := c.BoundFiles[p]
		if !ok || !sha40.MatchString(b.GitBlobSHA) || filepath.IsAbs(p) {
			t.Fatalf("invalid Event167 binding %s", p)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(p)))
		if err != nil || gitBlobSHA1(data) != b.GitBlobSHA {
			t.Fatalf("Event167 bound blob mismatch for %s", p)
		}
	}
}
