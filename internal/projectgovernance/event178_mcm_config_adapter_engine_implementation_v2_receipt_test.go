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

var event178PrivateGitObjectPattern = regexp.MustCompile(`^[0-9a-f]{40}$`)

type event178AdapterImplementationV2Receipt struct {
	SchemaVersion                                          string            `json:"schema_version"`
	Event                                                  int               `json:"event"`
	ParentEvent                                            int               `json:"parent_event"`
	Scope                                                  string            `json:"scope"`
	DevelopmentOnly                                        bool              `json:"development_only"`
	PlanningOnly                                           bool              `json:"planning_only"`
	ModelOnly                                              bool              `json:"model_only"`
	PrivateDevelopmentEvidence                             bool              `json:"private_development_evidence"`
	ExcludedFromPublicSnapshot                             bool              `json:"excluded_from_public_snapshot"`
	Status                                                 string            `json:"status"`
	NonSelfValidatingReceipt                               bool              `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool              `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool              `json:"receipt_commit_validates_itself"`
	ReceiptContainingHeadRequiresIndependentRevalidation   bool              `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationCommitSHA                                string            `json:"implementation_commit_sha"`
	ImplementationTreeSHA                                  string            `json:"implementation_tree_sha"`
	RoutingCommitSHA                                       string            `json:"routing_commit_sha"`
	RoutingTreeSHA                                         string            `json:"routing_tree_sha"`
	WorkflowBlobSHA                                        string            `json:"workflow_blob_sha"`
	ValidationRunID                                        int64             `json:"validation_run_id"`
	ValidationRunCompletedBeforeReceiptCreation            bool              `json:"validation_run_completed_before_receipt_creation"`
	ValidationJobIDs                                       map[string]int64  `json:"validation_job_ids"`
	ImplementationFileSHA256                               map[string]string `json:"implementation_file_sha256"`
	ValidationLanes                                        map[string]any    `json:"validation_lanes"`
	PublicReleaseBoundary                                  struct {
		PublicSnapshotAuthorized                           bool   `json:"public_snapshot_authorized"`
		CleanExportWithoutInheritedGitHistoryRequired      bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
		RequiredPrivacyCheck                               string `json:"required_privacy_check"`
		PrivacyOrSecretFindingFailsClosed                  bool   `json:"privacy_or_secret_finding_fails_closed"`
		DevelopmentRepositoryIdentityAllowedInPublicOutput bool   `json:"development_repository_identity_allowed_in_public_facing_output"`
		DevelopmentCommitIdentityAllowedInPublicOutput     bool   `json:"development_commit_identity_allowed_in_public_facing_output"`
		LocalAbsolutePathAllowedInPublicOutput             bool   `json:"local_absolute_path_allowed_in_public_facing_output"`
		WorkflowJobArtifactIdentityAllowedInPublicOutput   bool   `json:"workflow_job_check_artifact_identity_allowed_in_public_facing_output"`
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

func TestEvent178MCMConfigAdapterEngineImplementationV2OptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	receiptFile := filepath.Join(root, filepath.FromSlash(event178AdapterImplementationV2ReceiptPath))
	raw, err := os.ReadFile(receiptFile)
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}

	top := event178AssertExactObjectKeys(t, raw, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "model_only",
		"private_development_evidence", "excluded_from_public_snapshot", "status", "non_self_validating_receipt",
		"implementation_validation_completed_before_receipt_creation", "receipt_commit_validates_itself",
		"receipt_containing_head_requires_independent_revalidation", "implementation_commit_sha", "implementation_tree_sha",
		"routing_commit_sha", "routing_tree_sha", "workflow_blob_sha", "validation_run_id",
		"validation_run_completed_before_receipt_creation", "validation_job_ids", "implementation_file_sha256",
		"validation_lanes", "public_release_boundary", "safety_boundary",
	})
	event178AssertExactObjectKeys(t, top["validation_job_ids"], []string{"exact_head", "reproducibility_hardware", "codeql_sarif"})
	event178AssertExactObjectKeys(t, top["validation_lanes"], []string{
		"exact_head_lane", "reproducibility_hardware_lane", "codeql_sarif_lane",
		"exact_head_checkout", "scheme_b_isolation", "event178_allocation_receipt_continuity",
		"canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips",
		"utf8_secret_scan", "utf16_secret_scan", "event178_mcm_config_adapter_engine_implementation_v2",
		"complete_four_tier_adapter_accounting", "canonical_adapter_subject_binding", "canonical_phase_c_source_identity",
		"caller_identity_substitution_rejected", "single_phase_c_source_accounting", "canonical_phase_c_raw_admission",
		"typed_phase_c_admission_bypass_allowed", "case_fold_equivalent_phase_c_key_rejection", "canonical_phase_c_raw_bytes",
		"derived_assessment_evidence", "assessment_assertion_not_authoritative", "assessment_evidence_sha256",
		"deterministic_model_provenance", "independent_review_claimed", "deterministic_reason_code",
		"capability_prerequisite_binding", "phase_b_unknown_capability_non_substitution", "distinct_deterministic_evidence_instances",
		"case_fold_equivalent_json_key_rejection", "max_raw_decision_bytes", "exact_required_json_key_sets",
		"private_validation_chronology_bound", "single_parent_receipt_topology", "phase_b_real_local_capability_evidence",
		"phase_c_runtime_evidence", "phase_d_runtime_evidence", "phase_d_model_scope", "runtime_ui_or_write_authority_granted",
		"legacy_3000_5000_scale_continuity", "go_vet", "windows_race", "windows_race_tests_executed",
		"windows_race_pass_claimed", "reproducible_windows_runtime_identity", "read_only_hardware_validation",
		"self_hosted_codeql_sarif", "codeql_output_cleaned", "final_clean_tree",
	})
	event178AssertExactObjectKeys(t, top["public_release_boundary"], []string{
		"public_snapshot_authorized", "clean_export_without_inherited_git_history_required_before_future_public_snapshot",
		"required_privacy_check", "privacy_or_secret_finding_fails_closed",
		"development_repository_identity_allowed_in_public_facing_output", "development_commit_identity_allowed_in_public_facing_output",
		"local_absolute_path_allowed_in_public_facing_output", "workflow_job_check_artifact_identity_allowed_in_public_facing_output",
	})
	event178AssertExactObjectKeys(t, top["safety_boundary"], []string{
		"source_promotion_authorized", "production_merge_authorized", "runtime_action_authorized",
		"runtime_operational_execution_authorized", "game_or_mo2_execution_authorized", "filesystem_mutation_authorized",
		"installation_authorized", "mod_activation_authorized", "automatic_mod_deletion_authorized",
		"loot_or_load_order_apply_authorized", "formal_profile_write_authorized", "cloud_automatic_invocation_authorized",
		"public_release_authorized",
	})

	var receipt event178AdapterImplementationV2Receipt
	event176CapabilityDecodeStrictJSON(t, raw, &receipt)
	if receipt.SchemaVersion != "modops.event178-mcm-config-adapter-engine-implementation-validation-receipt.v2" || receipt.Event != 178 || receipt.ParentEvent != 177 || receipt.Scope != "DEVELOPMENT_ONLY_EVENT178_MCM_CONFIG_ADAPTER_ENGINE_PHASE_D_IMPLEMENTATION_V2" || !receipt.DevelopmentOnly || !receipt.PlanningOnly || !receipt.ModelOnly || !receipt.PrivateDevelopmentEvidence || !receipt.ExcludedFromPublicSnapshot || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentRevalidation || !receipt.ValidationRunCompletedBeforeReceiptCreation {
		t.Fatal("Event178 implementation V2 receipt identity or chronology declaration is invalid")
	}
	for name, value := range map[string]string{
		"implementation_commit_sha": receipt.ImplementationCommitSHA,
		"implementation_tree_sha":   receipt.ImplementationTreeSHA,
		"routing_commit_sha":        receipt.RoutingCommitSHA,
		"routing_tree_sha":          receipt.RoutingTreeSHA,
		"workflow_blob_sha":         receipt.WorkflowBlobSHA,
	} {
		if !event178PrivateGitObjectPattern.MatchString(value) {
			t.Fatalf("private chronology field %s is not an exact Git object identity", name)
		}
	}
	if receipt.ValidationRunID <= 0 {
		t.Fatal("private validation run identity is missing")
	}
	wantJobNames := []string{"codeql_sarif", "exact_head", "reproducibility_hardware"}
	gotJobNames := make([]string, 0, len(receipt.ValidationJobIDs))
	seenJobIDs := map[int64]struct{}{}
	for name, id := range receipt.ValidationJobIDs {
		gotJobNames = append(gotJobNames, name)
		if id <= 0 {
			t.Fatalf("validation job %s has no positive identity", name)
		}
		if _, dup := seenJobIDs[id]; dup {
			t.Fatal("required validation jobs share one job identity")
		}
		seenJobIDs[id] = struct{}{}
	}
	sort.Strings(gotJobNames)
	if !reflect.DeepEqual(gotJobNames, wantJobNames) {
		t.Fatalf("validation job identity set = %#v, want %#v", gotJobNames, wantJobNames)
	}

	contractRaw := event176CapabilityReadFile(t, root, event178AdapterImplementationV2ContractPath)
	var contract event178AdapterImplementationV2Contract
	event176CapabilityDecodeStrictJSON(t, contractRaw, &contract)
	wantPaths := event176CapabilitySortedKeys(contract.BoundFileSHA256)
	wantPaths = append(wantPaths, event178AdapterImplementationV2ContractPath, contract.WorkflowPath, contract.PredecessorAllocationReceiptPath)
	sort.Strings(wantPaths)
	if got := event176CapabilitySortedKeys(receipt.ImplementationFileSHA256); !reflect.DeepEqual(got, wantPaths) {
		t.Fatalf("receipt implementation file set = %#v, want %#v", got, wantPaths)
	}
	if _, selfBound := receipt.ImplementationFileSHA256[event178AdapterImplementationV2ReceiptPath]; selfBound {
		t.Fatal("receipt may not bind itself")
	}

	introductions := strings.Fields(event176CapabilityGit(t, root, "log", "--format=%H", "--", event178AdapterImplementationV2ReceiptPath))
	if len(introductions) != 1 {
		t.Fatalf("Event178 implementation V2 receipt must have one immutable introduction commit, got %d", len(introductions))
	}
	topology := strings.Fields(event176CapabilityGit(t, root, "rev-list", "--parents", "-n", "1", introductions[0]))
	if len(topology) != 2 || topology[0] != introductions[0] {
		t.Fatalf("Event178 implementation V2 receipt introduction must be exactly one-parent, got %#v", topology)
	}
	parent := topology[1]
	if parent != receipt.ImplementationCommitSHA {
		t.Fatal("receipt parent does not equal the independently identified implementation commit")
	}
	changed := strings.Fields(event176CapabilityGit(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", parent, introductions[0]))
	if !reflect.DeepEqual(changed, []string{event178AdapterImplementationV2ReceiptPath}) {
		t.Fatalf("receipt commit changed %#v, want receipt-only delta", changed)
	}
	if got := strings.TrimSpace(event176CapabilityGit(t, root, "rev-parse", parent+"^{tree}")); got != receipt.ImplementationTreeSHA {
		t.Fatal("implementation tree identity does not match receipt parent")
	}
	if got := strings.TrimSpace(event176CapabilityGit(t, root, "rev-parse", receipt.RoutingCommitSHA+"^{tree}")); got != receipt.RoutingTreeSHA {
		t.Fatal("routing tree identity does not match routing commit")
	}
	if got := strings.TrimSpace(event176CapabilityGit(t, root, "rev-parse", receipt.RoutingCommitSHA+":"+contract.WorkflowPath)); got != receipt.WorkflowBlobSHA {
		t.Fatal("workflow blob identity does not match routing commit")
	}
	event176CapabilityGit(t, root, "merge-base", "--is-ancestor", receipt.RoutingCommitSHA, receipt.ImplementationCommitSHA)

	predIntroductions := strings.Fields(event176CapabilityGit(t, root, "log", "--format=%H", "--", contract.PredecessorAllocationReceiptPath))
	if len(predIntroductions) != 1 {
		t.Fatalf("Event178 predecessor allocation receipt introduction count = %d, want 1", len(predIntroductions))
	}
	routingTopology := strings.Fields(event176CapabilityGit(t, root, "rev-list", "--parents", "-n", "1", receipt.RoutingCommitSHA))
	if len(routingTopology) != 2 || routingTopology[1] != predIntroductions[0] {
		t.Fatal("routing commit is not the direct workflow-only child of the Event178 allocation receipt")
	}
	routingChanged := strings.Fields(event176CapabilityGit(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predIntroductions[0], receipt.RoutingCommitSHA))
	if !reflect.DeepEqual(routingChanged, []string{contract.WorkflowPath}) {
		t.Fatalf("routing commit changed %#v, want workflow-only delta", routingChanged)
	}

	for _, path := range wantPaths {
		rawAtParent := event176CapabilityGitBytes(t, root, "show", parent+":"+path)
		if got, want := event176CapabilitySHA256(rawAtParent), receipt.ImplementationFileSHA256[path]; got != want {
			t.Fatalf("receipt parent byte binding mismatch for %s: got %s want %s", path, got, want)
		}
	}

	wantLanes := map[string]any{
		"exact_head_lane": "PASS", "reproducibility_hardware_lane": "PASS", "codeql_sarif_lane": "PASS",
		"exact_head_checkout": "PASS", "scheme_b_isolation": "PASS", "event178_allocation_receipt_continuity": "PASS",
		"canonical_formatting": "PASS", "go_mod_verify": "PASS", "full_repository_regression_without_receipt_test_skips": "PASS",
		"utf8_secret_scan": "PASS", "utf16_secret_scan": "PASS", "event178_mcm_config_adapter_engine_implementation_v2": "PASS",
		"complete_four_tier_adapter_accounting": "PASS", "canonical_adapter_subject_binding": "PASS", "canonical_phase_c_source_identity": "PASS",
		"caller_identity_substitution_rejected": "PASS", "single_phase_c_source_accounting": "PASS", "canonical_phase_c_raw_admission": "PASS",
		"typed_phase_c_admission_bypass_allowed": false, "case_fold_equivalent_phase_c_key_rejection": "PASS", "canonical_phase_c_raw_bytes": "PASS",
		"derived_assessment_evidence": "PASS", "assessment_assertion_not_authoritative": "PASS", "assessment_evidence_sha256": "PASS",
		"deterministic_model_provenance": "PASS", "independent_review_claimed": false, "deterministic_reason_code": "PASS",
		"capability_prerequisite_binding": "PASS", "phase_b_unknown_capability_non_substitution": "PASS", "distinct_deterministic_evidence_instances": "PASS",
		"case_fold_equivalent_json_key_rejection": "PASS", "max_raw_decision_bytes": float64(65536), "exact_required_json_key_sets": "PASS",
		"private_validation_chronology_bound": "PASS", "single_parent_receipt_topology": "PASS",
		"phase_b_real_local_capability_evidence": "OUTSTANDING_NOT_SUBSTITUTED", "phase_c_runtime_evidence": "RUNTIME_UNKNOWN",
		"phase_d_runtime_evidence": "RUNTIME_UNKNOWN", "phase_d_model_scope": "SYNTHETIC_ISOLATED_ONLY", "runtime_ui_or_write_authority_granted": false,
		"legacy_3000_5000_scale_continuity": "PASS", "go_vet": "PASS", "windows_race": "DEFERRED_NO_GCC",
		"windows_race_tests_executed": false, "windows_race_pass_claimed": false, "reproducible_windows_runtime_identity": "PASS",
		"read_only_hardware_validation": "PASS", "self_hosted_codeql_sarif": "PASS", "codeql_output_cleaned": "PASS", "final_clean_tree": "PASS",
	}
	if !reflect.DeepEqual(receipt.ValidationLanes, wantLanes) {
		t.Fatalf("validation lane closure mismatch: got %#v want %#v", receipt.ValidationLanes, wantLanes)
	}
	if receipt.PublicReleaseBoundary.PublicSnapshotAuthorized || !receipt.PublicReleaseBoundary.CleanExportWithoutInheritedGitHistoryRequired || receipt.PublicReleaseBoundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !receipt.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed || receipt.PublicReleaseBoundary.DevelopmentRepositoryIdentityAllowedInPublicOutput || receipt.PublicReleaseBoundary.DevelopmentCommitIdentityAllowedInPublicOutput || receipt.PublicReleaseBoundary.LocalAbsolutePathAllowedInPublicOutput || receipt.PublicReleaseBoundary.WorkflowJobArtifactIdentityAllowedInPublicOutput {
		t.Fatal("receipt public-release privacy boundary is widened")
	}
	s := receipt.SafetyBoundary
	if s.SourcePromotionAuthorized || s.ProductionMergeAuthorized || s.RuntimeActionAuthorized || s.RuntimeOperationalExecutionAuthorized || s.GameOrMO2ExecutionAuthorized || s.FilesystemMutationAuthorized || s.InstallationAuthorized || s.ModActivationAuthorized || s.AutomaticModDeletionAuthorized || s.LootOrLoadOrderApplyAuthorized || s.FormalProfileWriteAuthorized || s.CloudAutomaticInvocationAuthorized || s.PublicReleaseAuthorized {
		t.Fatal("receipt opens a forbidden safety authority")
	}
}
