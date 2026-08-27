package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent164OperationalCapacityRuntimeUseAuthorizationRequestContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	raw, err := os.ReadFile(filepath.Join(root, "config", "event164-operational-capacity-runtime-use-authorization-request-contract.json"))
	if err != nil {
		t.Fatalf("read Event164 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                        string   `json:"schema_version"`
		Event                                                int      `json:"event"`
		ParentEvent                                          int      `json:"parent_event"`
		DevelopmentOnly                                      bool     `json:"development_only"`
		PlanningOnly                                         bool     `json:"planning_only"`
		ProductionScopeIncluded                              bool     `json:"production_scope_included"`
		ValidatedEvent163ExecutionCommitReceiptRequired      bool     `json:"validated_event163_execution_commit_receipt_required"`
		ExactEvent163ExecutionCommitReconstructionRequired   bool     `json:"exact_event163_execution_commit_reconstruction_required"`
		AuthorizationWindowRevalidationRequired              bool     `json:"authorization_window_revalidation_required"`
		AuthorizationWindowRevalidationScope                 string   `json:"authorization_window_revalidation_scope"`
		MaxEvent163CommitToRequestDelaySeconds               int64    `json:"max_event163_commit_to_request_delay_seconds"`
		UpstreamExecutionAuthorizationReusableForRuntimeUse  bool     `json:"upstream_execution_authorization_reusable_for_runtime_use"`
		ExactBoundedCapacityBindingRequired                  bool     `json:"exact_bounded_capacity_binding_required"`
		FreshExternalRuntimeUseAuthorizationRequired         bool     `json:"fresh_external_runtime_use_authorization_required"`
		IndependentRuntimeUseAuthorizationReviewRequired     bool     `json:"independent_runtime_use_authorization_review_required"`
		SeparateRuntimeUseAuthorizationAdmissionGateRequired bool     `json:"separate_runtime_use_authorization_admission_gate_required"`
		SeparateRuntimeOperationalUseGateRequired            bool     `json:"separate_runtime_operational_use_gate_required"`
		OperationalCapacityUseAuthorizedByGate               bool     `json:"operational_capacity_use_authorized_by_gate"`
		OperationalCapacityUsePerformedByGate                bool     `json:"operational_capacity_use_performed_by_gate"`
		CapacityUsableForInstallation                        bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                       bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                         bool     `json:"production_capacity_authorized"`
		FilesystemObservationAuthorizedByGate                bool     `json:"filesystem_observation_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate                   bool     `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                        bool     `json:"runtime_action_authorized_by_gate"`
		DeletionAuthorizedByGate                             bool     `json:"deletion_authorized_by_gate"`
		SchemeBRoutingIsolationRequired                      bool     `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                           int      `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                     int      `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                    int      `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount        int      `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired              bool     `json:"routing_head_workflow_tree_equality_required"`
		ValidationHeadRoutingBaseAncestryRequired            bool     `json:"validation_head_routing_base_ancestry_required"`
		IsolatedEvent164DeltaRequired                        bool     `json:"isolated_event164_delta_required"`
		AutomaticPushProhibited                              bool     `json:"automatic_push_prohibited"`
		AutomaticScheduleProhibited                          bool     `json:"automatic_schedule_prohibited"`
		ValidationReceiptRequiredOnlyAfterImplementation     bool     `json:"validation_receipt_required_only_after_implementation_validation"`
		ReceiptHeadIndependentRevalidationRequired           bool     `json:"receipt_containing_head_requires_independent_revalidation"`
		RequiredTests                                        []string `json:"required_tests"`
		BoundFiles                                           map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		PublicReleaseBoundary struct {
			PublicSnapshotAuthorized                      bool   `json:"public_snapshot_authorized"`
			CleanExportWithoutInheritedGitHistoryRequired bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
			RequiredPrivacyCheck                          string `json:"required_privacy_check"`
			PrivacyOrSecretFindingFailsClosed             bool   `json:"privacy_or_secret_finding_fails_closed"`
		} `json:"public_release_boundary"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event164 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event164-operational-capacity-runtime-use-authorization-request-contract.v1" || contract.Event != 164 || contract.ParentEvent != 163 {
		t.Fatal("unexpected Event164 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent163ExecutionCommitReceiptRequired || !contract.ExactEvent163ExecutionCommitReconstructionRequired || !contract.AuthorizationWindowRevalidationRequired || contract.AuthorizationWindowRevalidationScope != "EVENT163_COMMIT_TIME_ONLY" || contract.MaxEvent163CommitToRequestDelaySeconds != OperationalCapacityRuntimeUseAuthorizationRequestMaxCommitDelaySeconds || contract.UpstreamExecutionAuthorizationReusableForRuntimeUse || !contract.ExactBoundedCapacityBindingRequired || !contract.FreshExternalRuntimeUseAuthorizationRequired || !contract.IndependentRuntimeUseAuthorizationReviewRequired || !contract.SeparateRuntimeUseAuthorizationAdmissionGateRequired || !contract.SeparateRuntimeOperationalUseGateRequired {
		t.Fatal("Event164 contract fail-closed prerequisites are incomplete")
	}
	if contract.OperationalCapacityUseAuthorizedByGate || contract.OperationalCapacityUsePerformedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized || contract.FilesystemObservationAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate || contract.DeletionAuthorizedByGate {
		t.Fatal("Event164 contract widens operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 19 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 14 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired || !contract.ValidationHeadRoutingBaseAncestryRequired || !contract.IsolatedEvent164DeltaRequired || !contract.AutomaticPushProhibited || !contract.AutomaticScheduleProhibited || !contract.ValidationReceiptRequiredOnlyAfterImplementation || !contract.ReceiptHeadIndependentRevalidationRequired {
		t.Fatal("Event164 Scheme-B or receipt contract is incomplete")
	}
	publicRelease := contract.PublicReleaseBoundary
	if publicRelease.PublicSnapshotAuthorized || !publicRelease.CleanExportWithoutInheritedGitHistoryRequired || publicRelease.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !publicRelease.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event164 public-release boundary is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event164 contract opens safety boundary %s", name)
		}
	}
	requiredTests := map[string]bool{
		"TestBuildOperationalCapacityRuntimeUseAuthorizationRequestRecordsBoundedRequestWithoutOperationalUse": false,
		"TestBuildOperationalCapacityRuntimeUseAuthorizationRequestRejectsExpiredOrDriftedCommit":              false,
		"TestBuildOperationalCapacityRuntimeUseAuthorizationRequestRejectsUnknownFieldsAndAuthorityWidening":   false,
		"TestEvent164OperationalCapacityRuntimeUseAuthorizationRequestContractBindings":                        false,
		"TestEvent164OperationalCapacityRuntimeUseAuthorizationRequestOptionalReceiptStructure":                false,
	}
	if len(contract.RequiredTests) != len(requiredTests) {
		t.Fatal("Event164 contract required-test coverage is not exact")
	}
	for _, name := range contract.RequiredTests {
		seen, ok := requiredTests[name]
		if !ok || seen {
			t.Fatalf("Event164 contract has unexpected or duplicate required test %s", name)
		}
		requiredTests[name] = true
	}
	requiredBoundFiles := []string{
		".github/workflows/pr-event164-operational-capacity-runtime-use-authorization-request-self-hosted-validation.yml",
		"config/event164-operational-capacity-runtime-use-authorization-request-policy.json",
		"internal/retentionplan/operational_capacity_runtime_use_authorization_request.go",
		"internal/retentionplan/operational_capacity_runtime_use_authorization_request_test.go",
		"internal/retentionplan/operational_capacity_runtime_use_authorization_request_contract_test.go",
		"internal/retentionplan/operational_capacity_runtime_use_authorization_request_receipt_test.go",
		"validation/checkpoints/event164-operational-capacity-runtime-use-authorization-request-v1.json",
		"config/event163-operational-capacity-execution-commit-validation-receipt.json",
		"config/event163-operational-capacity-execution-commit-contract.json",
		"internal/retentionplan/operational_capacity_execution_commit.go",
		"internal/retentionplan/operational_capacity_execution_commit_test.go",
	}
	if len(contract.BoundFiles) != len(requiredBoundFiles) {
		t.Fatal("Event164 contract bound-file coverage is not exact")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for _, requiredPath := range requiredBoundFiles {
		binding, ok := contract.BoundFiles[requiredPath]
		if !ok || requiredPath != filepath.ToSlash(requiredPath) || filepath.IsAbs(requiredPath) || strings.Contains(requiredPath, "..") || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event164 contract missing or unsafe bound file %s", requiredPath)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(requiredPath)))
		if err != nil {
			t.Fatalf("read Event164 bound file %s: %v", requiredPath, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event164 contract bound blob mismatch for %s", requiredPath)
		}
	}
}
