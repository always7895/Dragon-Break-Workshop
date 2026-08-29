package projectgovernance

import (
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

type event177SettingsImplementationReceipt struct {
	SchemaVersion                                          string            `json:"schema_version"`
	Event                                                  int               `json:"event"`
	ParentEvent                                            int               `json:"parent_event"`
	Scope                                                  string            `json:"scope"`
	DevelopmentOnly                                        bool              `json:"development_only"`
	PlanningOnly                                           bool              `json:"planning_only"`
	Status                                                 string            `json:"status"`
	NonSelfValidatingReceipt                               bool              `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool              `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool              `json:"receipt_commit_validates_itself"`
	ReceiptContainingHeadRequiresIndependentRevalidation   bool              `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationFileSHA256                               map[string]string `json:"implementation_file_sha256"`
	ValidationLanes                                        map[string]any    `json:"validation_lanes"`
	PublicReleaseBoundary                                  struct {
		PublicSnapshotAuthorized                      bool   `json:"public_snapshot_authorized"`
		CleanExportWithoutInheritedGitHistoryRequired bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
		RequiredPrivacyCheck                          string `json:"required_privacy_check"`
		PrivacyOrSecretFindingFailsClosed             bool   `json:"privacy_or_secret_finding_fails_closed"`
	} `json:"public_release_boundary"`
	SafetyBoundary struct {
		SourcePromotionAuthorized             bool `json:"source_promotion_authorized"`
		ProductionMergeAuthorized             bool `json:"production_merge_authorized"`
		RuntimeActionAuthorized               bool `json:"runtime_action_authorized"`
		RuntimeOperationalExecutionAuthorized bool `json:"runtime_operational_execution_authorized"`
		GameOrMO2ExecutionAuthorized          bool `json:"game_or_mo2_execution_authorized"`
		FilesystemMutationAuthorized          bool `json:"filesystem_mutation_authorized"`
		InstallationAuthorized                bool `json:"installation_authorized"`
		ModActivationAuthorized               bool `json:"mod_activation_authorized"`
		AutomaticModDeletionAuthorized        bool `json:"automatic_mod_deletion_authorized"`
		LootOrLoadOrderApplyAuthorized        bool `json:"loot_or_load_order_apply_authorized"`
		FormalProfileWriteAuthorized          bool `json:"formal_profile_write_authorized"`
		CloudAutomaticInvocationAuthorized    bool `json:"cloud_automatic_invocation_authorized"`
		PublicReleaseAuthorized               bool `json:"public_release_authorized"`
	} `json:"safety_boundary"`
}

func TestEvent177UnifiedRuntimeSettingsContractImplementationV1OptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	receiptFile := filepath.Join(root, filepath.FromSlash(event177SettingsImplementationReceiptPath))
	raw, err := os.ReadFile(receiptFile)
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	var receipt event177SettingsImplementationReceipt
	event176CapabilityDecodeStrictJSON(t, raw, &receipt)
	if receipt.SchemaVersion != "modops.event177-unified-runtime-settings-contract-implementation-validation-receipt.v1" || receipt.Event != 177 || receipt.ParentEvent != 176 || receipt.Scope != "DEVELOPMENT_ONLY_EVENT177_UNIFIED_RUNTIME_SETTINGS_CONTRACT_PHASE_C_IMPLEMENTATION" || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentRevalidation {
		t.Fatal("Event177 implementation receipt identity is invalid")
	}

	contractRaw := event176CapabilityReadFile(t, root, event177SettingsImplementationContractPath)
	var contract event177SettingsImplementationContract
	event176CapabilityDecodeStrictJSON(t, contractRaw, &contract)
	wantPaths := event176CapabilitySortedKeys(contract.BoundFileSHA256)
	wantPaths = append(wantPaths, event177SettingsImplementationContractPath, contract.WorkflowPath, contract.PredecessorAllocationReceiptPath)
	sort.Strings(wantPaths)
	if got := event176CapabilitySortedKeys(receipt.ImplementationFileSHA256); !reflect.DeepEqual(got, wantPaths) {
		t.Fatalf("receipt implementation file set = %#v, want %#v", got, wantPaths)
	}
	if _, selfBound := receipt.ImplementationFileSHA256[event177SettingsImplementationReceiptPath]; selfBound {
		t.Fatal("receipt may not bind itself")
	}

	introductions := strings.Fields(event176CapabilityGit(t, root, "log", "--format=%H", "--", event177SettingsImplementationReceiptPath))
	if len(introductions) != 1 {
		t.Fatalf("Event177 implementation receipt must have one immutable introduction commit, got %d", len(introductions))
	}
	parent := event176CapabilityGit(t, root, "rev-parse", introductions[0]+"^")
	changed := strings.Fields(event176CapabilityGit(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", parent, introductions[0]))
	if !reflect.DeepEqual(changed, []string{event177SettingsImplementationReceiptPath}) {
		t.Fatalf("receipt commit changed %#v, want receipt-only delta", changed)
	}
	for _, path := range wantPaths {
		rawAtParent := event176CapabilityGitBytes(t, root, "show", parent+":"+path)
		if got, want := event176CapabilitySHA256(rawAtParent), receipt.ImplementationFileSHA256[path]; got != want {
			t.Fatalf("receipt parent byte binding mismatch for %s: got %s want %s", path, got, want)
		}
	}

	wantLanes := map[string]any{
		"exact_head_checkout":                                       "PASS",
		"scheme_b_isolation":                                        "PASS",
		"event177_allocation_receipt_continuity":                    "PASS",
		"canonical_formatting":                                      "PASS",
		"go_mod_verify":                                             "PASS",
		"full_repository_regression_without_receipt_test_skips":     "PASS",
		"utf8_secret_scan":                                          "PASS",
		"utf16_secret_scan":                                         "PASS",
		"event177_unified_runtime_settings_contract_implementation": "PASS",
		"phase_b_real_local_capability_evidence":                    "OUTSTANDING_NOT_SUBSTITUTED",
		"phase_c_runtime_evidence":                                  "RUNTIME_UNKNOWN",
		"runtime_or_write_authority_granted":                        false,
		"legacy_3000_5000_scale_continuity":                         "PASS",
		"go_vet":                                                    "PASS",
		"windows_race":                                              "DEFERRED_NO_GCC",
		"windows_race_tests_executed":                               false,
		"windows_race_pass_claimed":                                 false,
		"reproducible_windows_runtime_identity":                     "PASS",
		"read_only_hardware_validation":                             "PASS",
		"self_hosted_codeql_sarif":                                  "PASS",
	}
	if !reflect.DeepEqual(receipt.ValidationLanes, wantLanes) {
		t.Fatalf("validation lane closure mismatch: got %#v want %#v", receipt.ValidationLanes, wantLanes)
	}
	if receipt.PublicReleaseBoundary.PublicSnapshotAuthorized || !receipt.PublicReleaseBoundary.CleanExportWithoutInheritedGitHistoryRequired || receipt.PublicReleaseBoundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !receipt.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("receipt public-release privacy boundary is widened")
	}
	s := receipt.SafetyBoundary
	if s.SourcePromotionAuthorized || s.ProductionMergeAuthorized || s.RuntimeActionAuthorized || s.RuntimeOperationalExecutionAuthorized || s.GameOrMO2ExecutionAuthorized || s.FilesystemMutationAuthorized || s.InstallationAuthorized || s.ModActivationAuthorized || s.AutomaticModDeletionAuthorized || s.LootOrLoadOrderApplyAuthorized || s.FormalProfileWriteAuthorized || s.CloudAutomaticInvocationAuthorized || s.PublicReleaseAuthorized {
		t.Fatal("receipt opens a forbidden safety authority")
	}
}
