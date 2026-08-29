package projectgovernance

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

const (
	event172ExecutionPlanContractPath = "config/event172-authorization-request-allocation-execution-plan-v1-contract.json"
	event172ExecutionPlanReceiptPath  = "config/event172-authorization-request-allocation-execution-plan-v1-validation-receipt.json"
	event172ExecutionPlanWorkflowPath = ".github/workflows/pr-event172-authorization-request-allocation-execution-plan-v1-self-hosted-validation.yml"
	event172PlanProposalContractPath  = "config/event172-authorization-request-allocation-proposal-v1-contract.json"
	event172PlanProposalReceiptPath   = "config/event172-authorization-request-allocation-proposal-v1-validation-receipt.json"
)

var event172PlanSHA40 = regexp.MustCompile(`^[0-9a-f]{40}$`)

type event172PlanDoc struct {
	SchemaVersion                       string                      `json:"schema_version"`
	Scope                               string                      `json:"scope"`
	DevelopmentOnly                     bool                        `json:"development_only"`
	PlanningOnly                        bool                        `json:"planning_only"`
	ProductionScopeIncluded             bool                        `json:"production_scope_included"`
	EventIdentityAllocated              bool                        `json:"event_identity_allocated"`
	AllocationActionAuthorized          bool                        `json:"allocation_action_authorized"`
	AllocationExecutionAuthorizedByPlan bool                        `json:"allocation_execution_authorized_by_this_plan"`
	ProposedEvent                       int                         `json:"proposed_event"`
	ProposedTrackID                     string                      `json:"proposed_track_id"`
	RequiredCurrentNext                 int                         `json:"required_current_next_unallocated_event"`
	RequiredValidatedPredecessor        int                         `json:"required_validated_predecessor_event"`
	TargetHistoricalLast                int                         `json:"target_historical_last_event"`
	TargetNext                          int                         `json:"target_next_unallocated_event"`
	TargetActive                        event172PlanAllocation      `json:"target_active_allocation"`
	ProposalReceiptPath                 string                      `json:"proposal_receipt_path"`
	ProposalScopeApproved               bool                        `json:"proposal_scope_approved_for_future_machine_allocation"`
	AtomicRegistryMutationRequired      bool                        `json:"atomic_registry_mutation_required"`
	PostMutationRevalidationRequired    bool                        `json:"post_mutation_independent_validation_required"`
	FreshAuthorizationRequired          bool                        `json:"fresh_external_runtime_use_authorization_still_required"`
	IndependentAuthReviewRequired       bool                        `json:"independent_runtime_use_authorization_review_still_required"`
	AuthorizationAdmissionRequired      bool                        `json:"separate_authorization_admission_gate_still_required"`
	RuntimeExecutionGateRequired        bool                        `json:"separate_runtime_operational_execution_gate_still_required"`
	BoundFiles                          map[string]event172PlanBlob `json:"bound_files"`
	ReceiptBinding                      event172PlanReceiptBinding  `json:"receipt_binding"`
	PublicBoundary                      event172PlanPublicBoundary  `json:"public_release_boundary"`
	Safety                              event172PlanSafety          `json:"safety_boundary"`
}

type event172PlanAllocation struct {
	TrackID    string `json:"track_id"`
	FirstEvent int    `json:"first_event"`
	LastEvent  int    `json:"last_event"`
}

type event172PlanBlob struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type event172PlanReceiptBinding struct {
	ReceiptPath             string `json:"receipt_path"`
	NoSelf                  bool   `json:"receipt_may_not_bind_itself"`
	BoundToPreReceipt       bool   `json:"implementation_evidence_is_bound_to_pre_receipt_head"`
	IndependentRevalidation bool   `json:"independent_receipt_head_revalidation_required"`
}

type event172PlanPublicBoundary struct {
	PublicSnapshotAuthorized bool   `json:"public_snapshot_authorized"`
	CleanExportRequired      bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
	PrivacyCheck             string `json:"required_privacy_check"`
	FailClosed               bool   `json:"privacy_or_secret_finding_fails_closed"`
	RepoIdentityAllowed      bool   `json:"development_repository_identity_allowed_in_public_facing_output"`
	CommitIdentityAllowed    bool   `json:"development_commit_identity_allowed_in_public_facing_output"`
	AbsolutePathAllowed      bool   `json:"local_absolute_path_allowed_in_public_facing_output"`
	ProfileNameAllowed       bool   `json:"profile_name_allowed_in_public_facing_output"`
	OSAccountAllowed         bool   `json:"os_account_name_allowed_in_public_facing_output"`
	InstallationIDAllowed    bool   `json:"installation_identity_allowed_in_public_facing_output"`
	WorkflowIdentityAllowed  bool   `json:"workflow_job_check_artifact_identity_allowed_in_public_facing_output"`
}

type event172PlanSafety struct {
	SourcePromotion          bool `json:"source_promotion_authorized"`
	ProductionMerge          bool `json:"production_merge_authorized"`
	RuntimeAction            bool `json:"runtime_action_authorized"`
	RuntimeExecution         bool `json:"runtime_operational_execution_authorized"`
	CapacityConsumption      bool `json:"operational_capacity_consumption_authorized"`
	GameOrMO2Access          bool `json:"game_or_mo2_access_authorized"`
	FilesystemMutation       bool `json:"filesystem_mutation_authorized"`
	Installation             bool `json:"installation_authorized"`
	MODActivation            bool `json:"mod_activation_authorized"`
	AutomaticMODDeletion     bool `json:"automatic_mod_deletion_authorized"`
	LOOTOrLoadOrderApply     bool `json:"loot_or_load_order_apply_authorized"`
	FormalProfileWrite       bool `json:"formal_profile_write_authorized"`
	CloudAutomaticInvocation bool `json:"cloud_automatic_invocation_authorized"`
	PublicRelease            bool `json:"public_release_authorized"`
}

func (s event172PlanSafety) any() bool {
	return s.SourcePromotion || s.ProductionMerge || s.RuntimeAction || s.RuntimeExecution || s.CapacityConsumption || s.GameOrMO2Access || s.FilesystemMutation || s.Installation || s.MODActivation || s.AutomaticMODDeletion || s.LOOTOrLoadOrderApply || s.FormalProfileWrite || s.CloudAutomaticInvocation || s.PublicRelease
}

type event172PlanReceipt struct {
	SchemaVersion           string                      `json:"schema_version"`
	Scope                   string                      `json:"scope"`
	DevelopmentOnly         bool                        `json:"development_only"`
	PlanningOnly            bool                        `json:"planning_only"`
	ProductionScopeIncluded bool                        `json:"production_scope_included"`
	Status                  string                      `json:"status"`
	NonSelf                 bool                        `json:"non_self_validating_receipt"`
	ImplementationFirst     bool                        `json:"implementation_validation_completed_before_receipt_creation"`
	SelfValidates           bool                        `json:"receipt_commit_validates_itself"`
	NeedsRevalidation       bool                        `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationHead      string                      `json:"implementation_validation_head"`
	RoutingHead             string                      `json:"routing_base_head"`
	ValidationLanes         map[string]any              `json:"validation_lanes"`
	BoundFiles              map[string]event172PlanBlob `json:"bound_files"`
	ReceiptBinding          event172PlanReceiptBinding  `json:"receipt_binding"`
	PublicBoundary          event172PlanPublicBoundary  `json:"public_release_boundary"`
	Safety                  event172PlanSafety          `json:"safety_boundary"`
}

func TestEvent172AuthorizationRequestAllocationExecutionPlanV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	var plan event172PlanDoc
	decodeEvent172PlanStrict(t, filepath.Join(root, filepath.FromSlash(event172ExecutionPlanContractPath)), &plan)

	if plan.SchemaVersion != "modops.event172-authorization-request-allocation-execution-plan-v1-contract.v1" || plan.Scope != "DEVELOPMENT_ONLY_EVENT172_AUTHORIZATION_REQUEST_ALLOCATION_EXECUTION_PLAN" || !plan.DevelopmentOnly || !plan.PlanningOnly || plan.ProductionScopeIncluded {
		t.Fatal("Event172 execution-plan identity or authority boundary invalid")
	}
	if plan.EventIdentityAllocated || plan.AllocationActionAuthorized || plan.AllocationExecutionAuthorizedByPlan {
		t.Fatal("execution plan must not itself allocate Event172 or authorize allocation execution")
	}
	if plan.ProposedEvent != 172 || plan.ProposedTrackID != "event172-runtime-operational-execution-fresh-runtime-use-authorization-request" || plan.RequiredCurrentNext != 172 || plan.RequiredValidatedPredecessor != 171 || plan.TargetHistoricalLast != 171 || plan.TargetNext != 173 {
		t.Fatal("Event172 execution-plan transition identity invalid")
	}
	if a := plan.TargetActive; a.TrackID != plan.ProposedTrackID || a.FirstEvent != 172 || a.LastEvent != 172 {
		t.Fatalf("Event172 target allocation invalid: %+v", a)
	}
	if plan.ProposalReceiptPath != event172PlanProposalReceiptPath || !plan.ProposalScopeApproved || !plan.AtomicRegistryMutationRequired || !plan.PostMutationRevalidationRequired || !plan.FreshAuthorizationRequired || !plan.IndependentAuthReviewRequired || !plan.AuthorizationAdmissionRequired || !plan.RuntimeExecutionGateRequired {
		t.Fatal("Event172 execution-plan preconditions or downstream gates weakened")
	}
	if plan.ReceiptBinding.ReceiptPath != event172ExecutionPlanReceiptPath || !plan.ReceiptBinding.NoSelf || !plan.ReceiptBinding.BoundToPreReceipt || !plan.ReceiptBinding.IndependentRevalidation {
		t.Fatal("Event172 execution-plan receipt binding invalid")
	}
	if !plan.PublicBoundary.CleanExportRequired || plan.PublicBoundary.PrivacyCheck != "scripts/check_public_privacy.py" || !plan.PublicBoundary.FailClosed || plan.PublicBoundary.PublicSnapshotAuthorized || plan.PublicBoundary.RepoIdentityAllowed || plan.PublicBoundary.CommitIdentityAllowed || plan.PublicBoundary.AbsolutePathAllowed || plan.PublicBoundary.ProfileNameAllowed || plan.PublicBoundary.OSAccountAllowed || plan.PublicBoundary.InstallationIDAllowed || plan.PublicBoundary.WorkflowIdentityAllowed {
		t.Fatal("Event172 execution-plan public-release boundary invalid")
	}
	if plan.Safety.any() {
		t.Fatal("Event172 execution plan widened runtime or production authority")
	}

	var historicalReceipt event172PlanReceipt
	decodeEvent172PlanStrict(t, filepath.Join(root, filepath.FromSlash(event172ExecutionPlanReceiptPath)), &historicalReceipt)
	historicalBindingRef := historicalReceipt.ImplementationHead
	if !event172PlanSHA40.MatchString(historicalBindingRef) {
		t.Fatal("Event172 execution-plan historical implementation binding is invalid")
	}

	expected := []string{
		"config/project-event-registry.json",
		"docs/PROJECT_GOVERNANCE.md",
		event172ExecutionPlanWorkflowPath,
		event172PlanProposalReceiptPath,
		event172PlanProposalContractPath,
		"config/event172-allocation-readiness-v1-validation-receipt.json",
		"config/event171-runtime-operational-execution-policy-decision-validation-receipt.json",
		"config/event171-policy-decision-allocation-v1-validation-receipt.json",
		"internal/projectgovernance/event172_authorization_request_allocation_execution_plan_v1_test.go",
	}
	if len(plan.BoundFiles) != len(expected) {
		t.Fatalf("Event172 execution-plan bound-file count = %d, want %d", len(plan.BoundFiles), len(expected))
	}
	for _, path := range expected {
		binding, ok := plan.BoundFiles[path]
		if !ok || !event172PlanSHA40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("missing or invalid execution-plan blob binding: %s", path)
		}
		if actual := event172PlanGit(t, root, "rev-parse", historicalBindingRef+":"+path); actual != binding.GitBlobSHA {
			t.Fatalf("Event172 execution-plan historical blob binding mismatch for %s: got %s want %s", path, actual, binding.GitBlobSHA)
		}
	}

	var registry struct {
		LatestValidatedEvent int `json:"latest_independently_validated_event"`
		Historical           struct {
			LastEvent int `json:"last_event"`
		} `json:"historical_event_range"`
		Active []struct {
			TrackID    string `json:"track_id"`
			FirstEvent int    `json:"first_event"`
			LastEvent  int    `json:"last_event"`
		} `json:"active_allocations"`
		Next int `json:"next_unallocated_event"`
	}
	registryRaw := []byte(event172PlanGit(t, root, "show", historicalBindingRef+":config/project-event-registry.json"))
	if err := json.Unmarshal(registryRaw, &registry); err != nil {
		t.Fatalf("decode historical canonical event registry: %v", err)
	}
	if registry.LatestValidatedEvent != 170 || registry.Historical.LastEvent != 170 || registry.Next != 172 || len(registry.Active) != 1 || registry.Active[0].TrackID != "event171-runtime-operational-execution-policy-decision" || registry.Active[0].FirstEvent != 171 || registry.Active[0].LastEvent != 171 {
		t.Fatal("execution-plan historical pre-allocation registry binding drifted")
	}

	var receipt event172PlanReceipt
	if err := decodeEvent172PlanFile(filepath.Join(root, filepath.FromSlash(event172ExecutionPlanReceiptPath)), &receipt); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("decode Event172 execution-plan receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event172-authorization-request-allocation-execution-plan-v1-validation-receipt.v1" || receipt.Scope != plan.Scope || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelf || !receipt.ImplementationFirst || receipt.SelfValidates || !receipt.NeedsRevalidation || !event172PlanSHA40.MatchString(receipt.ImplementationHead) || !event172PlanSHA40.MatchString(receipt.RoutingHead) {
		t.Fatal("Event172 execution-plan receipt sequencing invalid")
	}
	if receipt.ReceiptBinding != plan.ReceiptBinding || receipt.Safety.any() || receipt.PublicBoundary != plan.PublicBoundary {
		t.Fatal("Event172 execution-plan receipt boundary drift")
	}
	for _, key := range []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event172_proposal_receipt_continuity", "event172_remains_unallocated", "event172_allocation_execution_plan_semantics", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if value, ok := receipt.ValidationLanes[key].(string); !ok || value != "PASS" {
			t.Fatalf("Event172 execution-plan receipt lane %s invalid", key)
		}
	}
	if value, ok := receipt.ValidationLanes["windows_race"].(string); !ok || value != "DEFERRED_NO_GCC" {
		t.Fatal("Event172 execution-plan Windows race classification invalid")
	}
	if value, ok := receipt.ValidationLanes["windows_race_tests_executed"].(bool); !ok || value {
		t.Fatal("Event172 execution-plan race execution claim invalid")
	}
	if value, ok := receipt.ValidationLanes["windows_race_pass_claimed"].(bool); !ok || value {
		t.Fatal("Event172 execution-plan race PASS claim invalid")
	}
	if _, selfBound := receipt.BoundFiles[event172ExecutionPlanReceiptPath]; selfBound {
		t.Fatal("Event172 execution-plan receipt must not bind itself")
	}
	for path, binding := range receipt.BoundFiles {
		if !event172PlanSHA40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("invalid receipt blob binding for %s", path)
		}
		if actual := event172PlanGit(t, root, "rev-parse", fmt.Sprintf("%s:%s", receipt.ImplementationHead, path)); actual != binding.GitBlobSHA {
			t.Fatalf("historical receipt binding mismatch for %s", path)
		}
	}
}

func decodeEvent172PlanStrict(t *testing.T, path string, target any) {
	t.Helper()
	if err := decodeEvent172PlanFile(path, target); err != nil {
		t.Fatalf("decode %s: %v", path, err)
	}
}

func decodeEvent172PlanFile(path string, target any) error {
	raw, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err := dec.Decode(target); err != nil {
		return err
	}
	var extra any
	if err := dec.Decode(&extra); !errors.Is(err, io.EOF) {
		if err == nil {
			return fmt.Errorf("multiple JSON values")
		}
		return err
	}
	return nil
}

func event172PlanGit(t *testing.T, root string, args ...string) string {
	t.Helper()
	cmd := exec.Command("git", args...)
	cmd.Dir = root
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("git %s: %v: %s", strings.Join(args, " "), err, string(out))
	}
	return strings.TrimSpace(string(out))
}
