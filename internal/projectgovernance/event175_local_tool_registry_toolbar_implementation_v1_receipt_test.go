package projectgovernance

import (
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

type event175ImplementationReceipt struct {
	SchemaVersion                                          string            `json:"schema_version"`
	Event                                                  int               `json:"event"`
	ParentEvent                                            int               `json:"parent_event"`
	Scope                                                  string            `json:"scope"`
	DevelopmentOnly                                        bool              `json:"development_only"`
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

func TestEvent175LocalToolRegistryToolbarImplementationV1OptionalReceiptIntegrity(t *testing.T) {
	root := event175ImplementationRepositoryRoot(t)
	receiptFile := filepath.Join(root, filepath.FromSlash(event175ImplementationReceiptPath))
	raw, err := os.ReadFile(receiptFile)
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event175AssertPublicFacingPrivacyShape(t, raw)
	var receipt event175ImplementationReceipt
	event175DecodeStrictJSON(t, raw, &receipt)
	if receipt.SchemaVersion != "modops.event175-local-tool-registry-toolbar-implementation-validation-receipt.v1" || receipt.Event != 175 || receipt.ParentEvent != 174 || receipt.Scope != "DEVELOPMENT_ONLY_EVENT175_LOCAL_TOOL_REGISTRY_TOOLBAR_PHASE_A_IMPLEMENTATION" || !receipt.DevelopmentOnly || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentRevalidation {
		t.Fatal("Event175 implementation receipt identity is invalid")
	}

	contractRaw := event175ReadFile(t, root, event175ImplementationContractPath)
	var contract event175ImplementationContract
	event175DecodeStrictJSON(t, contractRaw, &contract)
	wantPaths := event175SortedKeys(contract.BoundFileSHA256)
	wantPaths = append(wantPaths, event175ImplementationContractPath)
	sort.Strings(wantPaths)
	if got := event175SortedKeys(receipt.ImplementationFileSHA256); !reflect.DeepEqual(got, wantPaths) {
		t.Fatalf("receipt implementation file set = %#v, want %#v", got, wantPaths)
	}
	if _, selfBound := receipt.ImplementationFileSHA256[event175ImplementationReceiptPath]; selfBound {
		t.Fatal("receipt may not bind itself")
	}

	receiptCommit := event175SingleReceiptIntroductionCommit(t, root)
	parent := event175Git(t, root, "rev-parse", receiptCommit+"^")
	changed := strings.Fields(event175Git(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", parent, receiptCommit))
	if !reflect.DeepEqual(changed, []string{event175ImplementationReceiptPath}) {
		t.Fatalf("receipt commit changed %#v, want receipt-only delta", changed)
	}
	for _, path := range wantPaths {
		rawAtParent := event175GitBytes(t, root, "show", parent+":"+path)
		if got, want := event175SHA256(rawAtParent), receipt.ImplementationFileSHA256[path]; got != want {
			t.Fatalf("receipt parent byte binding mismatch for %s: got %s want %s", path, got, want)
		}
	}

	wantLanes := map[string]any{
		"exact_head_checkout":                                   "PASS",
		"scheme_b_isolation":                                    "PASS",
		"event175_allocation_receipt_continuity":                "PASS",
		"canonical_formatting":                                  "PASS",
		"go_mod_verify":                                         "PASS",
		"full_repository_regression_without_receipt_test_skips": "PASS",
		"utf8_secret_scan":                                      "PASS",
		"utf16_secret_scan":                                     "PASS",
		"event175_local_tool_registry_toolbar_implementation":   "PASS",
		"legacy_3000_5000_scale_continuity":                     "PASS",
		"go_vet":                                                "PASS",
		"windows_race":                                          "DEFERRED_NO_GCC",
		"windows_race_tests_executed":                           false,
		"windows_race_pass_claimed":                             false,
		"reproducible_windows_runtime_identity":                 "PASS",
		"read_only_hardware_validation":                         "PASS",
		"self_hosted_codeql_sarif":                              "PASS",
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

func event175SingleReceiptIntroductionCommit(t *testing.T, root string) string {
	t.Helper()
	lines := strings.Fields(event175Git(t, root, "log", "--format=%H", "--", event175ImplementationReceiptPath))
	if len(lines) != 1 {
		t.Fatalf("Event175 implementation receipt must have one immutable introduction commit, got %d", len(lines))
	}
	return lines[0]
}

func event175Git(t *testing.T, root string, args ...string) string {
	t.Helper()
	return strings.TrimSpace(string(event175GitBytes(t, root, args...)))
}

func event175GitBytes(t *testing.T, root string, args ...string) []byte {
	t.Helper()
	cmd := exec.Command("git", args...)
	cmd.Dir = root
	out, err := cmd.Output()
	if err != nil {
		var exitErr *exec.ExitError
		if errors.As(err, &exitErr) {
			t.Fatalf("git %s failed: %s", strings.Join(args, " "), strings.TrimSpace(string(exitErr.Stderr)))
		}
		t.Fatalf("git %s failed: %v", strings.Join(args, " "), err)
	}
	return out
}
