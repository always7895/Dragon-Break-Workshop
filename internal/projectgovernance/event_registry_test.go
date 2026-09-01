package projectgovernance

import (
	"bytes"
	"crypto/sha256"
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
	registrySchema                        = "modops.project-event-registry.v2"
	registryReceiptPath                   = "config/project-event-registry-validation-receipt.json"
	registryPath                          = "config/project-event-registry.json"
	governanceDocPath                     = "docs/PROJECT_GOVERNANCE.md"
	registryTestPath                      = "internal/projectgovernance/event_registry_test.go"
	event170ContractPath                  = "config/event170-allocation-governance-v2-contract.json"
	event170ReceiptPath                   = "config/event170-allocation-governance-v2-validation-receipt.json"
	event170WorkflowPath                  = ".github/workflows/pr-event170-allocation-governance-v2-self-hosted-validation.yml"
	event170FunctionalReceiptPath         = "config/event170-runtime-operational-execution-policy-change-review-validation-receipt.json"
	event170HardeningReceiptPath          = "config/event170-v6-receipt-descendant-hardening-v2-validation-receipt.json"
	event171ReadinessReceiptPath          = "config/event171-allocation-readiness-v4-validation-receipt.json"
	event171ReadinessContractPath         = "config/event171-allocation-readiness-contract.json"
	event171ReadinessTestPath             = "internal/projectgovernance/event171_allocation_readiness_v4_test.go"
	event171ReadinessHardeningReceiptPath = "config/event171-readiness-receipt-descendant-hardening-v1-validation-receipt.json"
	event171ContractPath                  = "config/event171-policy-decision-allocation-v1-contract.json"
	event171PolicyPath                    = "config/event171-policy-decision-allocation-v1-policy.json"
	event171CheckpointPath                = "validation/checkpoints/event171-policy-decision-allocation-v1.json"
	event171ReceiptPath                   = "config/event171-policy-decision-allocation-v1-validation-receipt.json"
	event171WorkflowPath                  = ".github/workflows/pr-event171-allocation-governance-self-hosted-validation.yml"
)

var (
	lowercaseGitSHA  = regexp.MustCompile(`^[0-9a-f]{40}$`)
	canonicalTrackID = regexp.MustCompile(`^[a-z0-9]+(?:-[a-z0-9]+)*$`)
)

type projectEventRegistry struct {
	SchemaVersion             string               `json:"schema_version"`
	DevelopmentOnly           bool                 `json:"development_only"`
	LatestValidatedEvent      int                  `json:"latest_independently_validated_event"`
	LatestValidatedReceiptSHA string               `json:"latest_independently_validated_receipt_sha"`
	HistoricalEventRange      historicalEventRange `json:"historical_event_range"`
	ActiveAllocations         []eventAllocation    `json:"active_allocations"`
	NextUnallocatedEvent      int                  `json:"next_unallocated_event"`
	AllocationPolicy          allocationPolicy     `json:"allocation_policy"`
	CanonicalRoadmaps         canonicalRoadmaps    `json:"canonical_roadmaps"`
	SafetyBoundary            safetyBoundary       `json:"safety_boundary"`
}

type historicalEventRange struct {
	FirstEvent             int  `json:"first_event"`
	LastEvent              int  `json:"last_event"`
	ReallocationProhibited bool `json:"reallocation_prohibited"`
}

type eventAllocation struct {
	TrackID    string `json:"track_id"`
	FirstEvent int    `json:"first_event"`
	LastEvent  int    `json:"last_event"`
}

type allocationPolicy struct {
	ExactPredecessorReceiptRequired          bool `json:"exact_predecessor_receipt_required"`
	NonOverlappingRangesRequired             bool `json:"non_overlapping_ranges_required"`
	PreallocationWithoutApprovedScopeBlocked bool `json:"preallocation_without_approved_scope_prohibited"`
	DraftUnmergedValidationRequired          bool `json:"draft_unmerged_validation_required"`
	ReceiptHeadRevalidationRequired          bool `json:"receipt_head_independent_revalidation_required"`
}

type canonicalRoadmaps struct {
	RuntimeToolingIssue              int  `json:"runtime_tooling_issue"`
	GapRegisterIssue                 int  `json:"gap_register_issue"`
	RuntimeToolingEventNumbersBooked bool `json:"runtime_tooling_event_numbers_allocated"`
}

type safetyBoundary struct {
	AutomaticMODDeletionAuthorized     bool `json:"automatic_mod_deletion_authorized"`
	CloudAutomaticInvocationAuthorized bool `json:"cloud_automatic_invocation_authorized"`
	ConfigOrDriverWriteAuthorized      bool `json:"config_or_driver_write_authorized"`
	Event182Authorized                 bool `json:"event182_authorized"`
	FilesystemMutationAuthorized       bool `json:"filesystem_mutation_authorized"`
	FormalProfileWriteAuthorized       bool `json:"formal_profile_write_authorized"`
	GameOrMO2AccessAuthorized          bool `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized       bool `json:"game_or_mo2_execution_authorized"`
	InstallationAuthorized             bool `json:"installation_authorized"`
	LOOTOrLoadOrderApplyAuthorized     bool `json:"loot_or_load_order_apply_authorized"`
	MODActivationAuthorized            bool `json:"mod_activation_authorized"`
	OperationalCapacityAuthorized      bool `json:"operational_capacity_consumption_authorized"`
	ProcessTerminationAuthorized       bool `json:"process_termination_authorized"`
	ProductionMergeAuthorized          bool `json:"production_merge_authorized"`
	PublicReleaseAuthorized            bool `json:"public_release_authorized"`
	RuntimeActionAuthorized            bool `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized           bool `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized             bool `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized            bool `json:"runtime_launch_authorized"`
	RuntimeOperationalAuthorized       bool `json:"runtime_operational_execution_authorized"`
	SaveOrCosaveWriteAuthorized        bool `json:"save_or_cosave_write_authorized"`
	ShaderOrPostprocessAuthorized      bool `json:"shader_or_postprocess_injection_authorized"`
	SKSELaunchAuthorized               bool `json:"skse_launch_authorized"`
	SourcePromotionAuthorized          bool `json:"source_promotion_authorized"`
}

var registryTopLevelKeys = []string{
	"active_allocations", "allocation_policy", "canonical_roadmaps", "development_only", "historical_event_range",
	"latest_independently_validated_event", "latest_independently_validated_receipt_sha", "next_unallocated_event",
	"safety_boundary", "schema_version",
}

var registrySafetyBoundaryKeys = []string{
	"automatic_mod_deletion_authorized", "cloud_automatic_invocation_authorized", "config_or_driver_write_authorized",
	"event182_authorized", "filesystem_mutation_authorized", "formal_profile_write_authorized",
	"game_or_mo2_access_authorized", "game_or_mo2_execution_authorized", "installation_authorized",
	"loot_or_load_order_apply_authorized", "mod_activation_authorized", "operational_capacity_consumption_authorized",
	"process_termination_authorized", "production_merge_authorized", "public_release_authorized",
	"runtime_action_authorized", "runtime_capture_authorized", "runtime_input_authorized", "runtime_launch_authorized",
	"runtime_operational_execution_authorized", "save_or_cosave_write_authorized",
	"shader_or_postprocess_injection_authorized", "skse_launch_authorized", "source_promotion_authorized",
}

type registryValidationReceipt struct {
	SchemaVersion                                string                 `json:"schema_version"`
	DevelopmentOnly                              bool                   `json:"development_only"`
	Status                                       string                 `json:"status"`
	NonSelfValidatingReceipt                     bool                   `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeBuild bool                   `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                 bool                   `json:"receipt_commit_validates_itself"`
	ReceiptHeadRequiresIndependentRevalidation   bool                   `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationValidationHead                 string                 `json:"implementation_validation_head"`
	ImplementationTreeSHA                        string                 `json:"implementation_tree_sha"`
	ValidatedEvent168ReceiptSHA                  string                 `json:"validated_event168_receipt_sha"`
	ValidationRun                                registryValidationRun  `json:"validation_run"`
	ValidationLanes                              map[string]string      `json:"validation_lanes"`
	BoundFiles                                   map[string]blobBinding `json:"bound_files"`
	SafetyBoundary                               safetyBoundary         `json:"safety_boundary"`
}

type registryValidationRun struct {
	WorkflowRunID   int64  `json:"workflow_run_id"`
	JobID           int64  `json:"job_id"`
	AllRequiredJobs string `json:"all_required_jobs"`
}

type blobBinding struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type event170AllocationGovernanceV2Contract struct {
	SchemaVersion                                string                 `json:"schema_version"`
	Event                                        int                    `json:"event"`
	ParentEvent                                  int                    `json:"parent_event"`
	Scope                                        string                 `json:"scope"`
	DevelopmentOnly                              bool                   `json:"development_only"`
	PlanningOnly                                 bool                   `json:"planning_only"`
	ProductionScopeIncluded                      bool                   `json:"production_scope_included"`
	CanonicalPredecessorReceiptSHA               string                 `json:"canonical_predecessor_receipt_sha"`
	CanonicalPredecessorTreeSHA                  string                 `json:"canonical_predecessor_tree_sha"`
	CanonicalPredecessorFunctionalReceiptPath    string                 `json:"canonical_predecessor_functional_receipt_path"`
	CanonicalPredecessorFunctionalReceiptBlobSHA string                 `json:"canonical_predecessor_functional_receipt_blob_sha"`
	Event169AllocationReceiptCommitSHA           string                 `json:"event169_allocation_receipt_commit_sha"`
	Event169AllocationReceiptBlobSHA             string                 `json:"event169_allocation_receipt_blob_sha"`
	Event169AcceptedHardeningReceiptCommitSHA    string                 `json:"event169_accepted_hardening_receipt_commit_sha"`
	Event169AcceptedHardeningReceiptBlobSHA      string                 `json:"event169_accepted_hardening_receipt_blob_sha"`
	RoutingBaseHead                              string                 `json:"routing_base_head"`
	WorkflowGitBlobSHA                           string                 `json:"workflow_git_blob_sha"`
	RegistryPath                                 string                 `json:"registry_path"`
	GovernanceDocumentPath                       string                 `json:"governance_document_path"`
	RegistryTestPath                             string                 `json:"registry_test_path"`
	WorkflowPath                                 string                 `json:"workflow_path"`
	ActiveAllocation                             eventAllocation        `json:"active_allocation"`
	NextUnallocatedEvent                         int                    `json:"next_unallocated_event"`
	StrictUnknownFieldReject                     bool                   `json:"strict_unknown_field_rejection_required"`
	CanonicalInputOrder                          bool                   `json:"canonical_input_order_required"`
	ContiguousRanges                             bool                   `json:"contiguous_ranges_required"`
	FullRepositoryRegression                     bool                   `json:"full_repository_regression_required"`
	GoModVerify                                  bool                   `json:"go_mod_verify_required"`
	GoVet                                        bool                   `json:"go_vet_required"`
	UTF8SecretScan                               bool                   `json:"utf8_secret_scan_required"`
	UTF16SecretScan                              bool                   `json:"utf16_secret_scan_required"`
	ReproducibleWindows                          bool                   `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardware                             bool                   `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIF                        bool                   `json:"self_hosted_codeql_sarif_required"`
	NonSelfValidatingReceipt                     bool                   `json:"non_self_validating_receipt_required_after_implementation_validation"`
	WindowsRace                                  event170WindowsRace    `json:"windows_race_without_gcc"`
	AllocationActionAuthorized                   bool                   `json:"allocation_action_authorized"`
	BoundFiles                                   map[string]blobBinding `json:"bound_files"`
	SafetyBoundary                               safetyBoundary         `json:"safety_boundary"`
}

type event170WindowsRace struct {
	Classification string `json:"classification"`
	TestsExecuted  bool   `json:"tests_executed"`
	PassClaimed    bool   `json:"pass_claimed"`
}

type event170AllocationGovernanceV2Receipt struct {
	SchemaVersion                                          string                  `json:"schema_version"`
	Event                                                  int                     `json:"event"`
	ParentEvent                                            int                     `json:"parent_event"`
	Scope                                                  string                  `json:"scope"`
	DevelopmentOnly                                        bool                    `json:"development_only"`
	PlanningOnly                                           bool                    `json:"planning_only"`
	ProductionScopeIncluded                                bool                    `json:"production_scope_included"`
	Status                                                 string                  `json:"status"`
	NonSelfValidatingReceipt                               bool                    `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool                    `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool                    `json:"receipt_commit_validates_itself"`
	ReceiptHeadRequiresIndependentRevalidation             bool                    `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationValidationHead                           string                  `json:"implementation_validation_head"`
	ImplementationTreeSHA                                  string                  `json:"implementation_tree_sha"`
	RoutingBaseHead                                        string                  `json:"routing_base_head"`
	WorkflowTreeSHA                                        string                  `json:"workflow_tree_sha"`
	WorkflowGitBlobSHA                                     string                  `json:"workflow_git_blob_sha"`
	CanonicalPredecessorReceiptSHA                         string                  `json:"canonical_predecessor_receipt_sha"`
	CanonicalPredecessorTreeSHA                            string                  `json:"canonical_predecessor_tree_sha"`
	CanonicalPredecessorFunctionalReceiptBlobSHA           string                  `json:"canonical_predecessor_functional_receipt_blob_sha"`
	Event169AllocationReceiptCommitSHA                     string                  `json:"event169_allocation_receipt_commit_sha"`
	Event169AllocationReceiptBlobSHA                       string                  `json:"event169_allocation_receipt_blob_sha"`
	Event169AcceptedHardeningReceiptCommitSHA              string                  `json:"event169_accepted_hardening_receipt_commit_sha"`
	Event169AcceptedHardeningReceiptBlobSHA                string                  `json:"event169_accepted_hardening_receipt_blob_sha"`
	ValidationRun                                          event170ValidationRun   `json:"implementation_validation_run"`
	ValidationLanes                                        event170ValidationLanes `json:"validation_lanes"`
	BoundFiles                                             map[string]blobBinding  `json:"bound_files"`
	SafetyBoundary                                         safetyBoundary          `json:"safety_boundary"`
}

type event170ValidationRun struct {
	WorkflowRunID                       int64  `json:"workflow_run_id"`
	PullRequestNumber                   int64  `json:"pull_request_number"`
	ExactHeadQualityJobID               int64  `json:"exact_head_quality_job_id"`
	ReproducibleWindowsAndHardwareJobID int64  `json:"reproducible_windows_and_hardware_job_id"`
	CodeQLSelfHostedJobID               int64  `json:"codeql_self_hosted_job_id"`
	AllRequiredJobs                     string `json:"all_required_jobs"`
}

type event170ValidationLanes struct {
	ExactHeadCheckout                           string              `json:"exact_head_checkout"`
	SchemeBIsolation                            string              `json:"scheme_b_isolation"`
	CanonicalEvent169PredecessorBinding         string              `json:"canonical_event169_predecessor_binding"`
	Event169AllocationReceiptContinuity         string              `json:"event169_allocation_receipt_continuity"`
	Event169HardeningReceiptContinuity          string              `json:"event169_hardening_receipt_continuity"`
	CanonicalFormatting                         string              `json:"canonical_formatting"`
	GoModVerify                                 string              `json:"go_mod_verify"`
	FullRepositoryRegressionWithoutReceiptSkips string              `json:"full_repository_regression_without_receipt_test_skips"`
	UTF8SecretScan                              string              `json:"utf8_secret_scan"`
	UTF16SecretScan                             string              `json:"utf16_secret_scan"`
	Event170MachineAllocationSemantics          string              `json:"event170_machine_allocation_semantics"`
	Legacy30005000ScaleContinuity               string              `json:"legacy_3000_5000_scale_continuity"`
	GoVet                                       string              `json:"go_vet"`
	WindowsRace                                 event170WindowsRace `json:"windows_race"`
	ReproducibleWindowsRuntimeIdentity          string              `json:"reproducible_windows_runtime_identity"`
	ReadOnlyHardwareValidation                  string              `json:"read_only_hardware_validation"`
	SelfHostedCodeQLSARIF                       string              `json:"self_hosted_codeql_sarif"`
}

type event171PolicyDecisionAllocationArtifact struct {
	SchemaVersion                           string                 `json:"schema_version"`
	Event                                   int                    `json:"event"`
	ParentEvent                             int                    `json:"parent_event"`
	Scope                                   string                 `json:"scope"`
	DevelopmentOnly                         bool                   `json:"development_only"`
	PlanningOnly                            bool                   `json:"planning_only"`
	ProductionScopeIncluded                 bool                   `json:"production_scope_included"`
	CanonicalPredecessorReceiptSHA          string                 `json:"canonical_predecessor_receipt_sha"`
	CanonicalPredecessorTreeSHA             string                 `json:"canonical_predecessor_tree_sha"`
	CanonicalPredecessorParentSHA           string                 `json:"canonical_predecessor_parent_sha"`
	CanonicalPredecessorReceiptPath         string                 `json:"canonical_predecessor_receipt_path"`
	CanonicalPredecessorReceiptBlobSHA      string                 `json:"canonical_predecessor_receipt_blob_sha"`
	CanonicalPredecessorReceiptBytes        int                    `json:"canonical_predecessor_receipt_bytes"`
	CanonicalPredecessorReceiptSHA256       string                 `json:"canonical_predecessor_receipt_sha256"`
	RoutingBaseHead                         string                 `json:"routing_base_head"`
	WorkflowTreeSHA                         string                 `json:"workflow_tree_sha"`
	WorkflowGitBlobSHA                      string                 `json:"workflow_git_blob_sha"`
	RegistryPath                            string                 `json:"registry_path"`
	GovernanceDocumentPath                  string                 `json:"governance_document_path"`
	RegistryTestPath                        string                 `json:"registry_test_path"`
	WorkflowPath                            string                 `json:"workflow_path"`
	LatestIndependentlyValidatedEventMustBe int                    `json:"latest_independently_validated_event_must_be"`
	HistoricalLastEventMustBe               int                    `json:"historical_last_event_must_be"`
	ActiveAllocation                        eventAllocation        `json:"active_allocation"`
	NextUnallocatedEvent                    int                    `json:"next_unallocated_event"`
	DuplicateKeyRejectionRequired           bool                   `json:"duplicate_key_rejection_required"`
	StrictUnknownFieldRejectionRequired     bool                   `json:"strict_unknown_field_rejection_required"`
	CanonicalInputOrderRequired             bool                   `json:"canonical_input_order_required"`
	ContiguousRangesRequired                bool                   `json:"contiguous_ranges_required"`
	FullRepositoryRegressionRequired        bool                   `json:"full_repository_regression_required"`
	GoModVerifyRequired                     bool                   `json:"go_mod_verify_required"`
	GoVetRequired                           bool                   `json:"go_vet_required"`
	UTF8SecretScanRequired                  bool                   `json:"utf8_secret_scan_required"`
	UTF16SecretScanRequired                 bool                   `json:"utf16_secret_scan_required"`
	ReproducibleWindowsRequired             bool                   `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardwareRequired                bool                   `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIFRequired           bool                   `json:"self_hosted_codeql_sarif_required"`
	NonSelfValidatingReceiptRequired        bool                   `json:"non_self_validating_receipt_required_after_implementation_validation"`
	WindowsRace                             event170WindowsRace    `json:"windows_race_without_gcc"`
	AllocationActionAuthorized              bool                   `json:"allocation_action_authorized"`
	BoundFiles                              map[string]blobBinding `json:"bound_files"`
	ReceiptBinding                          event171ReceiptBinding `json:"receipt_binding"`
	SafetyBoundary                          safetyBoundary         `json:"safety_boundary"`
}

type event171ReceiptBinding struct {
	ReceiptPath                                 string `json:"receipt_path"`
	ReceiptMayNotBindItself                     bool   `json:"receipt_may_not_bind_itself"`
	ImplementationEvidenceBoundToPreReceiptHead bool   `json:"implementation_evidence_is_bound_to_pre_receipt_head"`
	IndependentReceiptHeadRevalidationRequired  bool   `json:"independent_receipt_head_revalidation_required"`
}

type event171PolicyDecisionAllocationReceipt struct {
	SchemaVersion                                          string                 `json:"schema_version"`
	Event                                                  int                    `json:"event"`
	ParentEvent                                            int                    `json:"parent_event"`
	Scope                                                  string                 `json:"scope"`
	DevelopmentOnly                                        bool                   `json:"development_only"`
	PlanningOnly                                           bool                   `json:"planning_only"`
	ProductionScopeIncluded                                bool                   `json:"production_scope_included"`
	Status                                                 string                 `json:"status"`
	NonSelfValidatingReceipt                               bool                   `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool                   `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool                   `json:"receipt_commit_validates_itself"`
	ReceiptHeadRequiresIndependentRevalidation             bool                   `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationValidationHead                           string                 `json:"implementation_validation_head"`
	ImplementationTreeSHA                                  string                 `json:"implementation_tree_sha"`
	RoutingBaseHead                                        string                 `json:"routing_base_head"`
	WorkflowTreeSHA                                        string                 `json:"workflow_tree_sha"`
	WorkflowGitBlobSHA                                     string                 `json:"workflow_git_blob_sha"`
	CanonicalPredecessorReceiptSHA                         string                 `json:"canonical_predecessor_receipt_sha"`
	CanonicalPredecessorTreeSHA                            string                 `json:"canonical_predecessor_tree_sha"`
	CanonicalPredecessorReceiptBlobSHA                     string                 `json:"canonical_predecessor_receipt_blob_sha"`
	ValidationRun                                          event170ValidationRun  `json:"implementation_validation_run"`
	ValidationLanes                                        map[string]any         `json:"validation_lanes"`
	BoundFiles                                             map[string]blobBinding `json:"bound_files"`
	ReceiptBinding                                         event171ReceiptBinding `json:"receipt_binding"`
	SafetyBoundary                                         safetyBoundary         `json:"safety_boundary"`
}

type event169AllocationGovernanceArtifact struct {
	SchemaVersion                 string                 `json:"schema_version"`
	Event                         int                    `json:"event"`
	ParentEvent                   int                    `json:"parent_event"`
	Scope                         string                 `json:"scope"`
	DevelopmentOnly               bool                   `json:"development_only"`
	PlanningOnly                  bool                   `json:"planning_only"`
	ProductionScopeIncluded       bool                   `json:"production_scope_included"`
	Event168ReceiptSHA            string                 `json:"event168_validated_receipt_sha"`
	CanonicalSequencingReceiptSHA string                 `json:"canonical_sequencing_receipt_sha"`
	DescendantHardeningReceiptSHA string                 `json:"descendant_hardening_receipt_sha"`
	RoutingBaseHead               string                 `json:"routing_base_head"`
	WorkflowTreeSHA               string                 `json:"workflow_tree_sha"`
	RegistryPath                  string                 `json:"registry_path"`
	GovernanceDocumentPath        string                 `json:"governance_document_path"`
	RegistryTestPath              string                 `json:"registry_test_path"`
	WorkflowPath                  string                 `json:"workflow_path"`
	ActiveAllocation              eventAllocation        `json:"active_allocation"`
	NextUnallocatedEvent          int                    `json:"next_unallocated_event"`
	StrictUnknownFieldReject      bool                   `json:"strict_unknown_field_rejection_required"`
	CanonicalInputOrder           bool                   `json:"canonical_input_order_required"`
	ContiguousRanges              bool                   `json:"contiguous_ranges_required"`
	FullRepositoryRegression      bool                   `json:"full_repository_regression_required"`
	Event151Through168            bool                   `json:"event151_through_event168_continuity_required"`
	Event166Through168Receipt     bool                   `json:"event166_through_event168_receipt_continuity_required"`
	LegacyScale                   bool                   `json:"legacy_3000_5000_scale_continuity_required"`
	GoVet                         bool                   `json:"go_vet_required"`
	ReproducibleWindows           bool                   `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardware              bool                   `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIF         bool                   `json:"self_hosted_codeql_sarif_required"`
	NonSelfValidatingReceipt      bool                   `json:"non_self_validating_receipt_required_after_implementation_validation"`
	AllocationActionAuthorized    bool                   `json:"allocation_action_authorized"`
	BoundFiles                    map[string]blobBinding `json:"bound_files"`
	SafetyBoundary                safetyBoundary         `json:"safety_boundary"`
}

type event169AllocationReceipt struct {
	SchemaVersion                                          string                              `json:"schema_version"`
	Event                                                  int                                 `json:"event"`
	ParentEvent                                            int                                 `json:"parent_event"`
	Scope                                                  string                              `json:"scope"`
	DevelopmentOnly                                        bool                                `json:"development_only"`
	PlanningOnly                                           bool                                `json:"planning_only"`
	ProductionScopeIncluded                                bool                                `json:"production_scope_included"`
	Status                                                 string                              `json:"status"`
	NonSelfValidatingReceipt                               bool                                `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool                                `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool                                `json:"receipt_commit_validates_itself"`
	ReceiptHeadRequiresIndependentRevalidation             bool                                `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationValidationHead                           string                              `json:"implementation_validation_head"`
	ImplementationTreeSHA                                  string                              `json:"implementation_tree_sha"`
	RoutingBaseHead                                        string                              `json:"routing_base_head"`
	WorkflowTreeSHA                                        string                              `json:"workflow_tree_sha"`
	Event168ReceiptSHA                                     string                              `json:"event168_validated_receipt_sha"`
	CanonicalSequencingReceiptSHA                          string                              `json:"canonical_sequencing_receipt_sha"`
	DescendantHardeningReceiptSHA                          string                              `json:"descendant_hardening_receipt_sha"`
	ImplementationValidationRun                            event169ImplementationValidationRun `json:"implementation_validation_run"`
	ValidationLanes                                        event169ValidationLanes             `json:"validation_lanes"`
	BoundFiles                                             map[string]blobBinding              `json:"bound_files"`
	SafetyBoundary                                         safetyBoundary                      `json:"safety_boundary"`
}

type event169ImplementationValidationRun struct {
	WorkflowRunID                       int64  `json:"workflow_run_id"`
	PullRequestNumber                   int64  `json:"pull_request_number"`
	ExactHeadQualityJobID               int64  `json:"exact_head_quality_job_id"`
	ReproducibleWindowsAndHardwareJobID int64  `json:"reproducible_windows_and_hardware_job_id"`
	CodeQLSelfHostedJobID               int64  `json:"codeql_self_hosted_job_id"`
	AllRequiredJobs                     string `json:"all_required_jobs"`
}

type event169WindowsRace struct {
	Classification string `json:"classification"`
	TestsExecuted  bool   `json:"tests_executed"`
	PassClaimed    bool   `json:"pass_claimed"`
}

type event169ValidationLanes struct {
	ExactHeadCheckout                               string              `json:"exact_head_checkout"`
	SchemeBIsolation                                string              `json:"scheme_b_isolation"`
	CanonicalFormatting                             string              `json:"canonical_formatting"`
	FullRepositoryRegressionWithoutReceiptTestSkips string              `json:"full_repository_regression_without_receipt_test_skips"`
	UTF8SecretScan                                  string              `json:"utf8_secret_scan"`
	UTF16SecretScan                                 string              `json:"utf16_secret_scan"`
	RegistrySemantics                               string              `json:"registry_semantics"`
	Event166ReceiptContinuity                       string              `json:"event166_receipt_descendant_continuity"`
	Event167ReceiptContinuity                       string              `json:"event167_receipt_descendant_continuity"`
	Event168ReceiptContinuity                       string              `json:"event168_receipt_descendant_continuity"`
	Event151Through168Continuity                    string              `json:"event151_through_event168_continuity"`
	Legacy30005000ScaleContinuity                   string              `json:"legacy_3000_5000_scale_continuity"`
	GoVet                                           string              `json:"go_vet"`
	WindowsRace                                     event169WindowsRace `json:"windows_race"`
	ReproducibleWindowsRuntimeIdentity              string              `json:"reproducible_windows_runtime_identity"`
	ReadOnlyHardwareValidation                      string              `json:"read_only_hardware_validation"`
	SelfHostedCodeQLSARIF                           string              `json:"self_hosted_codeql_sarif"`
}

func TestProjectEventRegistryIsCanonicalAndNonOverlapping(t *testing.T) {
	root := repositoryRoot(t)
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(registryPath)))
	if err != nil {
		t.Fatal(err)
	}
	object, err := strictRepairObject(raw, registryTopLevelKeys)
	if err != nil {
		t.Fatal(err)
	}
	for key, expected := range map[string][]string{
		"historical_event_range": {"first_event", "last_event", "reallocation_prohibited"},
		"allocation_policy": {
			"draft_unmerged_validation_required", "exact_predecessor_receipt_required", "non_overlapping_ranges_required",
			"preallocation_without_approved_scope_prohibited", "receipt_head_independent_revalidation_required",
		},
		"canonical_roadmaps": {"gap_register_issue", "runtime_tooling_event_numbers_allocated", "runtime_tooling_issue"},
		"safety_boundary":    registrySafetyBoundaryKeys,
	} {
		if err := strictRepairExactKeys(strictRepairMap(object, key), expected); err != nil {
			t.Fatalf("registry %s: %v", key, err)
		}
	}
	allocations, ok := object["active_allocations"].([]any)
	if !ok || len(allocations) != 9 {
		t.Fatal("registry active allocations are not the exact nine-entry array")
	}
	for i, value := range allocations {
		allocation, ok := value.(map[string]any)
		if !ok {
			t.Fatalf("registry active allocation %d is not an object", i)
		}
		if err := strictRepairExactKeys(allocation, []string{"first_event", "last_event", "track_id"}); err != nil {
			t.Fatalf("registry active allocation %d: %v", i, err)
		}
	}
	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)

	if registry.SchemaVersion != registrySchema || !registry.DevelopmentOnly {
		t.Fatal("unexpected event registry schema or authority boundary")
	}
	if registry.LatestValidatedEvent != 172 {
		t.Fatalf("latest independently validated event = %d, want 172", registry.LatestValidatedEvent)
	}
	if registry.LatestValidatedReceiptSHA != "5b05b733bb1cde201679d5593aaed114cbef8b80" {
		t.Fatalf("latest validated receipt identity is invalid or stale: %q", registry.LatestValidatedReceiptSHA)
	}

	historical := registry.HistoricalEventRange
	if historical.FirstEvent != 1 || historical.LastEvent != registry.LatestValidatedEvent || !historical.ReallocationProhibited {
		t.Fatalf("historical range is not closed against reallocation: %+v", historical)
	}
	if len(registry.ActiveAllocations) != 9 {
		t.Fatalf("active allocation count = %d, want exactly nine", len(registry.ActiveAllocations))
	}
	if allocation := registry.ActiveAllocations[0]; allocation.TrackID != "event173-runtime-operational-execution-fresh-runtime-use-authorization-admission" || allocation.FirstEvent != 173 || allocation.LastEvent != 173 {
		t.Fatalf("unexpected Event173 allocation: %+v", allocation)
	}
	if allocation := registry.ActiveAllocations[1]; allocation.TrackID != "event174-runtime-operational-execution-gate" || allocation.FirstEvent != 174 || allocation.LastEvent != 174 {
		t.Fatalf("unexpected Event174 allocation: %+v", allocation)
	}
	if allocation := registry.ActiveAllocations[2]; allocation.TrackID != "event175-local-tool-registry-toolbar-phase-a" || allocation.FirstEvent != 175 || allocation.LastEvent != 175 {
		t.Fatalf("unexpected Event175 allocation: %+v", allocation)
	}
	if allocation := registry.ActiveAllocations[3]; allocation.TrackID != "event176-creation-kit-papyrus-capability-attestation-phase-b" || allocation.FirstEvent != 176 || allocation.LastEvent != 176 {
		t.Fatalf("unexpected Event176 allocation: %+v", allocation)
	}
	if allocation := registry.ActiveAllocations[4]; allocation.TrackID != "event177-unified-runtime-settings-contract-phase-c" || allocation.FirstEvent != 177 || allocation.LastEvent != 177 {
		t.Fatalf("unexpected Event177 allocation: %+v", allocation)
	}
	if allocation := registry.ActiveAllocations[5]; allocation.TrackID != "event178-mcm-config-adapter-engine-phase-d" || allocation.FirstEvent != 178 || allocation.LastEvent != 178 {
		t.Fatalf("unexpected Event178 allocation: %+v", allocation)
	}
	if allocation := registry.ActiveAllocations[6]; allocation.TrackID != "event179-isolated-game-canary-supervisor-phase-e" || allocation.FirstEvent != 179 || allocation.LastEvent != 179 {
		t.Fatalf("unexpected Event179 allocation: %+v", allocation)
	}
	if allocation := registry.ActiveAllocations[7]; allocation.TrackID != "event180-action-animation-scenario-runner-phase-f" || allocation.FirstEvent != 180 || allocation.LastEvent != 180 {
		t.Fatalf("unexpected Event180 allocation: %+v", allocation)
	}
	if allocation := registry.ActiveAllocations[8]; allocation.TrackID != "event181-visual-lighting-qa-harness-phase-g" || allocation.FirstEvent != 181 || allocation.LastEvent != 181 {
		t.Fatalf("unexpected Event181 allocation: %+v", allocation)
	}
	if err := validateNextUnallocatedEvent(registry); err != nil {
		t.Fatal(err)
	}

	policy := registry.AllocationPolicy
	if !policy.ExactPredecessorReceiptRequired || !policy.NonOverlappingRangesRequired || !policy.PreallocationWithoutApprovedScopeBlocked || !policy.DraftUnmergedValidationRequired || !policy.ReceiptHeadRevalidationRequired {
		t.Fatalf("allocation policy is incomplete: %+v", policy)
	}
	roadmaps := registry.CanonicalRoadmaps
	if roadmaps.RuntimeToolingIssue != 63 || roadmaps.GapRegisterIssue != 120 || !roadmaps.RuntimeToolingEventNumbersBooked {
		t.Fatalf("canonical roadmap references or allocation state drifted: %+v", roadmaps)
	}
	if registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("event registry widened development-only authority")
	}

	if err := validateAllocations(registry.ActiveAllocations, historical.LastEvent); err != nil {
		t.Fatal(err)
	}
}

func TestProjectEventRegistryOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	receiptFile := filepath.Join(root, filepath.FromSlash(registryReceiptPath))
	var receipt registryValidationReceipt
	if err := decodeStrictFile(receiptFile, &receipt); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("decode optional registry receipt: %v", err)
	}

	if receipt.SchemaVersion != "modops.project-event-registry-validation-receipt.v1" || !receipt.DevelopmentOnly {
		t.Fatal("unexpected registry receipt identity or authority boundary")
	}
	if receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeBuild || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptHeadRequiresIndependentRevalidation {
		t.Fatal("registry receipt sequencing flags are invalid")
	}
	if !lowercaseGitSHA.MatchString(receipt.ImplementationValidationHead) || !lowercaseGitSHA.MatchString(receipt.ImplementationTreeSHA) || receipt.ValidatedEvent168ReceiptSHA != "da1362f750411e70c9edca2c8df7fadbb1d05157" {
		t.Fatal("registry receipt Git identities are invalid or stale")
	}
	if receipt.ValidationRun.WorkflowRunID <= 0 || receipt.ValidationRun.JobID <= 0 || receipt.ValidationRun.AllRequiredJobs != "PASS" {
		t.Fatalf("registry validation run evidence is incomplete: %+v", receipt.ValidationRun)
	}

	expectedLanes := []string{
		"canonical_gofmt",
		"clean_working_tree",
		"exact_nine_file_delta",
		"full_repository_tests",
		"go_mod_verify",
		"go_vet",
		"registry_semantics",
		"utf16_secret_scan",
		"utf8_secret_scan",
		"workflow_tree_unchanged",
	}
	if len(receipt.ValidationLanes) != len(expectedLanes) {
		t.Fatalf("registry receipt validation lane count = %d, want %d", len(receipt.ValidationLanes), len(expectedLanes))
	}
	for _, lane := range expectedLanes {
		if receipt.ValidationLanes[lane] != "PASS" {
			t.Fatalf("registry receipt lane %q = %q, want PASS", lane, receipt.ValidationLanes[lane])
		}
	}

	expectedFiles := []string{
		registryPath,
		governanceDocPath,
		registryTestPath,
		"config/event166-operational-capacity-runtime-use-preflight-contract.json",
		"config/event167-operational-capacity-runtime-use-commit-contract.json",
		"config/event168-runtime-operational-execution-blockade-contract.json",
		"internal/retentionplan/operational_capacity_runtime_use_preflight_receipt_test.go",
		"internal/retentionplan/operational_capacity_runtime_use_commit_receipt_test.go",
		"internal/retentionplan/runtime_operational_execution_blockade_receipt_test.go",
	}
	if len(receipt.BoundFiles) != len(expectedFiles) {
		t.Fatalf("registry receipt bound-file count = %d, want %d", len(receipt.BoundFiles), len(expectedFiles))
	}
	if _, selfBound := receipt.BoundFiles[registryReceiptPath]; selfBound {
		t.Fatal("registry receipt must not bind itself")
	}

	touching := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", registryReceiptPath))
	if len(touching) != 1 {
		t.Fatalf("registry receipt must have exactly one immutable introduction commit: %v", touching)
	}
	receiptCommit := touching[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[0] != receiptCommit || parents[1] != receipt.ImplementationValidationHead {
		t.Fatalf("registry receipt must have exactly the validated implementation parent: %v", parents)
	}
	if tree := gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+"^{tree}"); tree != receipt.ImplementationTreeSHA {
		t.Fatalf("implementation tree mismatch: got %s want %s", tree, receipt.ImplementationTreeSHA)
	}
	changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationValidationHead, receiptCommit))
	if len(changed) != 1 || changed[0] != registryReceiptPath {
		t.Fatalf("receipt commit must change only %s: %v", registryReceiptPath, changed)
	}
	if receiptBlob := gitOutput(t, root, "rev-parse", receiptCommit+":"+registryReceiptPath); receiptBlob != gitOutput(t, root, "rev-parse", "HEAD:"+registryReceiptPath) {
		t.Fatal("registry receipt bytes changed after immutable introduction")
	}
	if implementationWorkflows := gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":.github/workflows"); implementationWorkflows != gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") {
		t.Fatal("registry receipt introduction changed workflow bytes")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receipt.ValidatedEvent168ReceiptSHA, receiptCommit)
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")

	for _, path := range expectedFiles {
		binding, ok := receipt.BoundFiles[path]
		if !ok || !lowercaseGitSHA.MatchString(binding.GitBlobSHA) {
			t.Fatalf("missing or invalid blob binding for %s", path)
		}
		actual := gitOutput(t, root, "rev-parse", fmt.Sprintf("%s:%s", receipt.ImplementationValidationHead, path))
		if actual != binding.GitBlobSHA {
			t.Fatalf("historical blob mismatch for %s: got %s want %s", path, actual, binding.GitBlobSHA)
		}
	}
	if receipt.SafetyBoundary.anyAuthorized() {
		t.Fatal("registry receipt widened development-only authority")
	}
}

func TestProjectEventRegistryRejectsFailClosedAllocationDrift(t *testing.T) {
	base := []eventAllocation{{TrackID: "event171-runtime-operational-execution-policy-decision", FirstEvent: 171, LastEvent: 171}}
	cases := []struct {
		name        string
		allocations []eventAllocation
		historical  int
	}{
		{"duplicate exact track", append(append([]eventAllocation{}, base...), eventAllocation{TrackID: base[0].TrackID, FirstEvent: 172, LastEvent: 172}), 170},
		{"trim equivalent track", []eventAllocation{{TrackID: " event171-runtime-operational-execution-policy-decision", FirstEvent: 171, LastEvent: 171}}, 170},
		{"case equivalent track", []eventAllocation{{TrackID: "Event171-runtime-operational-execution-policy-decision", FirstEvent: 171, LastEvent: 171}}, 170},
		{"invalid track id", []eventAllocation{{TrackID: "event171_runtime_operational_execution_policy_decision", FirstEvent: 171, LastEvent: 171}}, 170},
		{"noncanonical input order", []eventAllocation{{TrackID: "event172-follow-up", FirstEvent: 172, LastEvent: 172}, base[0]}, 170},
		{"overlap", append(append([]eventAllocation{}, base...), eventAllocation{TrackID: "event171-overlap", FirstEvent: 171, LastEvent: 172}), 170},
		{"historical reuse", []eventAllocation{{TrackID: "event170-reuse", FirstEvent: 170, LastEvent: 170}}, 170},
		{"noncontiguous gap", append(append([]eventAllocation{}, base...), eventAllocation{TrackID: "event173-gap", FirstEvent: 173, LastEvent: 173}), 170},
	}
	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			if err := validateAllocations(testCase.allocations, testCase.historical); err == nil {
				t.Fatal("allocation drift was accepted")
			}
		})
	}

	root := repositoryRoot(t)
	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)
	registry.NextUnallocatedEvent = 174
	if err := validateNextUnallocatedEvent(registry); err == nil {
		t.Fatal("wrong next-event value was accepted")
	}

	for _, raw := range []string{
		`{"unknown_top_level":true}`,
		`{"historical_event_range":{"unknown_nested":true}}`,
		`{"active_allocations":[{"unknown_nested":true}]}`,
		`{"schema_version":"a","schema_version":"b"}`,
		`{"active_allocations":[{"track_id":"a","track_id":"b"}]}`,
	} {
		var decoded projectEventRegistry
		if err := decodeStrictJSON([]byte(raw), &decoded); err == nil {
			t.Fatalf("unknown field input was accepted: %s", raw)
		}
	}
}

func TestProjectEvent169AllocationGovernanceArtifactsAreStrict(t *testing.T) {
	root := repositoryRoot(t)
	const receiptPath = "config/event169-allocation-governance-validation-receipt.json"
	var receipt event169AllocationReceipt
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(receiptPath)), &receipt)
	implementationHead := receipt.ImplementationValidationHead
	artifacts := []struct {
		path   string
		schema string
	}{
		{"config/event169-allocation-governance-contract.json", "modops.event169-allocation-governance-contract.v1"},
		{"config/event169-allocation-governance-policy.json", "modops.event169-allocation-governance-policy.v1"},
		{"validation/checkpoints/event169-allocation-governance-v1.json", "modops.event169-allocation-governance-validation-request.v1"},
	}
	for _, artifactSpec := range artifacts {
		t.Run(artifactSpec.path, func(t *testing.T) {
			var artifact event169AllocationGovernanceArtifact
			strictJSONFile(t, filepath.Join(root, filepath.FromSlash(artifactSpec.path)), &artifact)
			if artifact.SchemaVersion != artifactSpec.schema || artifact.Event != 169 || artifact.ParentEvent != 168 || artifact.Scope != "DEVELOPMENT_ONLY_EVENT169_ALLOCATION_GOVERNANCE" || !artifact.DevelopmentOnly || !artifact.PlanningOnly || artifact.ProductionScopeIncluded {
				t.Fatalf("unexpected Event169 artifact identity or authority boundary: %+v", artifact)
			}
			if artifact.Event168ReceiptSHA != "da1362f750411e70c9edca2c8df7fadbb1d05157" || artifact.CanonicalSequencingReceiptSHA != "97d4b4f4a6b9207fa745017eaea62eaa9c5eef99" || artifact.DescendantHardeningReceiptSHA != "208552c3d990b44a04dbeb36c75ca61fa0a0260f" || artifact.RoutingBaseHead != "598a57fe8418a18c3bf006b1668308943fd37df4" || artifact.WorkflowTreeSHA != "5b627f11652604956208943637cbf1835f4758ec" {
				t.Fatal("Event169 artifact receipt or routing binding drifted")
			}
			if artifact.RegistryPath != registryPath || artifact.GovernanceDocumentPath != governanceDocPath || artifact.RegistryTestPath != registryTestPath || artifact.WorkflowPath != ".github/workflows/pr-event169-allocation-governance-self-hosted-validation.yml" {
				t.Fatal("Event169 artifact path binding drifted")
			}
			if artifact.ActiveAllocation.TrackID != "event169-runtime-operational-execution-policy-change-request" || artifact.ActiveAllocation.FirstEvent != 169 || artifact.ActiveAllocation.LastEvent != 169 || artifact.NextUnallocatedEvent != 170 || !artifact.StrictUnknownFieldReject || !artifact.CanonicalInputOrder || !artifact.ContiguousRanges || !artifact.NonSelfValidatingReceipt || artifact.AllocationActionAuthorized || artifact.SafetyBoundary.anyAuthorized() {
				t.Fatal("Event169 artifact allocation or safety boundary drifted")
			}
			if artifactSpec.schema == "modops.event169-allocation-governance-validation-request.v1" && (!artifact.FullRepositoryRegression || !artifact.Event151Through168 || !artifact.Event166Through168Receipt || !artifact.LegacyScale || !artifact.GoVet || !artifact.ReproducibleWindows || !artifact.ReadOnlyHardware || !artifact.SelfHostedCodeQLSARIF) {
				t.Fatal("Event169 validation checkpoint is incomplete")
			}
			expectedBoundFiles := []string{registryPath, governanceDocPath, registryTestPath, artifact.WorkflowPath}
			if len(artifact.BoundFiles) != len(expectedBoundFiles) {
				t.Fatalf("bound file count = %d, want %d", len(artifact.BoundFiles), len(expectedBoundFiles))
			}
			for _, path := range expectedBoundFiles {
				binding, ok := artifact.BoundFiles[path]
				if !ok || !lowercaseGitSHA.MatchString(binding.GitBlobSHA) {
					t.Fatalf("missing bound file %s", path)
				}
				if actual := gitOutput(t, root, "rev-parse", implementationHead+":"+path); actual != binding.GitBlobSHA {
					t.Fatalf("bound blob %s = %s, want %s", path, binding.GitBlobSHA, actual)
				}
			}
			if tree := gitOutput(t, root, "rev-parse", artifact.RoutingBaseHead+":.github/workflows"); tree != artifact.WorkflowTreeSHA || tree != gitOutput(t, root, "rev-parse", implementationHead+":.github/workflows") {
				t.Fatal("workflow tree binding drifted")
			}
		})
	}
}

func TestProjectEvent169AllocationGovernanceOptionalReceiptIntegrity(t *testing.T) {
	const receiptPath = "config/event169-allocation-governance-validation-receipt.json"
	root := repositoryRoot(t)
	var receipt event169AllocationReceipt
	if err := decodeStrictFile(filepath.Join(root, filepath.FromSlash(receiptPath)), &receipt); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("decode optional Event169 receipt: %v", err)
	}
	if err := decodeStrictJSON([]byte(`{"unknown_receipt_field":true}`), &event169AllocationReceipt{}); err == nil {
		t.Fatal("Event169 receipt unknown field was accepted")
	}
	if err := decodeStrictJSON([]byte(`{"validation_lanes":{"windows_race":{"unknown_nested":true}}}`), &event169AllocationReceipt{}); err == nil {
		t.Fatal("Event169 receipt nested validation-lane unknown field was accepted")
	}
	if receipt.SchemaVersion != "modops.event169-allocation-governance-validation-receipt.v1" || receipt.Event != 169 || receipt.ParentEvent != 168 || receipt.Scope != "DEVELOPMENT_ONLY_EVENT169_ALLOCATION_GOVERNANCE" || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptHeadRequiresIndependentRevalidation {
		t.Fatal("Event169 receipt identity or flags are invalid")
	}
	if !lowercaseGitSHA.MatchString(receipt.ImplementationValidationHead) || !lowercaseGitSHA.MatchString(receipt.ImplementationTreeSHA) || receipt.RoutingBaseHead != "598a57fe8418a18c3bf006b1668308943fd37df4" || receipt.WorkflowTreeSHA != "5b627f11652604956208943637cbf1835f4758ec" || receipt.Event168ReceiptSHA != "da1362f750411e70c9edca2c8df7fadbb1d05157" || receipt.CanonicalSequencingReceiptSHA != "97d4b4f4a6b9207fa745017eaea62eaa9c5eef99" || receipt.DescendantHardeningReceiptSHA != "208552c3d990b44a04dbeb36c75ca61fa0a0260f" {
		t.Fatal("Event169 receipt Git bindings are invalid")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsAndHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event169 receipt implementation run is incomplete")
	}
	lanes := receipt.ValidationLanes
	for _, lane := range []string{lanes.ExactHeadCheckout, lanes.SchemeBIsolation, lanes.CanonicalFormatting, lanes.FullRepositoryRegressionWithoutReceiptTestSkips, lanes.UTF8SecretScan, lanes.UTF16SecretScan, lanes.RegistrySemantics, lanes.Event166ReceiptContinuity, lanes.Event167ReceiptContinuity, lanes.Event168ReceiptContinuity, lanes.Event151Through168Continuity, lanes.Legacy30005000ScaleContinuity, lanes.GoVet, lanes.ReproducibleWindowsRuntimeIdentity, lanes.ReadOnlyHardwareValidation, lanes.SelfHostedCodeQLSARIF} {
		if lane != "PASS" {
			t.Fatal("Event169 receipt validation lane is not PASS")
		}
	}
	if lanes.WindowsRace.Classification != "DEFERRED_NO_GCC" || lanes.WindowsRace.TestsExecuted || lanes.WindowsRace.PassClaimed {
		t.Fatal("Event169 receipt Windows race classification is invalid")
	}
	expectedFiles := []string{registryPath, governanceDocPath, registryTestPath, "config/event169-allocation-governance-contract.json", "config/event169-allocation-governance-policy.json", "validation/checkpoints/event169-allocation-governance-v1.json", ".github/workflows/pr-event169-allocation-governance-self-hosted-validation.yml"}
	if len(receipt.BoundFiles) != len(expectedFiles) {
		t.Fatal("Event169 receipt bound-file cardinality is invalid")
	}
	if _, selfBound := receipt.BoundFiles[receiptPath]; selfBound {
		t.Fatal("Event169 receipt must not bind itself")
	}
	for _, path := range expectedFiles {
		binding, ok := receipt.BoundFiles[path]
		if !ok || !lowercaseGitSHA.MatchString(binding.GitBlobSHA) || binding.GitBlobSHA != gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":"+path) {
			t.Fatalf("Event169 receipt bound blob is invalid: %s", path)
		}
	}
	touching := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", receiptPath))
	if len(touching) != 1 {
		t.Fatal("Event169 receipt must have one immutable introduction")
	}
	receiptCommit := touching[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != receipt.ImplementationValidationHead {
		t.Fatal("Event169 receipt parent is not the implementation head")
	}
	if gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+"^{tree}") != receipt.ImplementationTreeSHA {
		t.Fatal("Event169 receipt implementation tree mismatch")
	}
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receipt.ImplementationValidationHead))
	if len(implementationParents) != 2 || implementationParents[1] != receipt.RoutingBaseHead {
		t.Fatal("Event169 implementation parent is not routing head")
	}
	implementationDelta := nonEmptyLines(gitOutput(t, root, "diff", "--name-only", receipt.RoutingBaseHead+".."+receipt.ImplementationValidationHead))
	if len(implementationDelta) != 6 {
		t.Fatal("Event169 implementation delta cardinality is invalid")
	}
	for _, path := range expectedFiles[:6] {
		if !contains(implementationDelta, path) {
			t.Fatalf("Event169 implementation path missing: %s", path)
		}
	}
	receiptDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationValidationHead, receiptCommit))
	if len(receiptDelta) != 1 || receiptDelta[0] != receiptPath {
		t.Fatal("Event169 receipt must be receipt-only")
	}
	if gitOutput(t, root, "rev-parse", receipt.RoutingBaseHead+":.github/workflows") != receipt.WorkflowTreeSHA || gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":.github/workflows") != receipt.WorkflowTreeSHA || gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA {
		t.Fatal("Event169 receipt workflow tree mismatch")
	}
	for _, ancestor := range []string{receipt.Event168ReceiptSHA, receipt.CanonicalSequencingReceiptSHA, receipt.DescendantHardeningReceiptSHA, receipt.RoutingBaseHead, receipt.ImplementationValidationHead} {
		gitOutput(t, root, "merge-base", "--is-ancestor", ancestor, receiptCommit)
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
	if gitOutput(t, root, "rev-parse", "HEAD:"+receiptPath) != gitOutput(t, root, "rev-parse", receiptCommit+":"+receiptPath) {
		t.Fatal("Event169 receipt bytes changed after introduction")
	}
	if receipt.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event169 receipt widened safety authority")
	}
}

func TestEvent170AllocationGovernanceV2ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	var contract event170AllocationGovernanceV2Contract
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(event170ContractPath)), &contract)

	if contract.SchemaVersion != "modops.event170-allocation-governance-v2-contract.v1" || contract.Event != 170 || contract.ParentEvent != 169 || contract.Scope != "DEVELOPMENT_ONLY_EVENT170_ALLOCATION_GOVERNANCE_V2" || !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded {
		t.Fatalf("Event170 contract identity or authority boundary drifted: %+v", contract)
	}
	if contract.CanonicalPredecessorReceiptSHA != "03a8e320dd0030dc713ca25e72d44d87b1b06fe3" || contract.CanonicalPredecessorTreeSHA != "720d0a9a114c537e90414ee76f4cad24b58f285b" || contract.CanonicalPredecessorFunctionalReceiptPath != "config/event169-runtime-operational-execution-policy-change-request-validation-receipt.json" || contract.CanonicalPredecessorFunctionalReceiptBlobSHA != "9f30beb9a25d4425b17aec01657e8fc2a19b8913" {
		t.Fatal("Event170 contract canonical predecessor binding drifted")
	}
	if contract.Event169AllocationReceiptCommitSHA != "0cc59dc872e74bb7b87042be7e092019987a79a5" || contract.Event169AllocationReceiptBlobSHA != "35c04701a751bd05b895dbc4c3391da29d351b8b" || contract.Event169AcceptedHardeningReceiptCommitSHA != "766dee7016902986bbf5e048e5e8f6edc2e932b0" || contract.Event169AcceptedHardeningReceiptBlobSHA != "5e0150e787105d2c95786f69aeb588a46a8c8d60" {
		t.Fatal("Event170 contract final Event169 artifact binding drifted")
	}
	if contract.RoutingBaseHead != "9c1bfff6ed14124a98d0724d42705b1a29c503be" || !lowercaseGitSHA.MatchString(contract.WorkflowGitBlobSHA) || contract.RegistryPath != registryPath || contract.GovernanceDocumentPath != governanceDocPath || contract.RegistryTestPath != registryTestPath || contract.WorkflowPath != event170WorkflowPath {
		t.Fatal("Event170 contract route, workflow, or path binding drifted")
	}
	if allocation := contract.ActiveAllocation; allocation.TrackID != "event170-runtime-operational-execution-policy-change-review" || allocation.FirstEvent != 170 || allocation.LastEvent != 170 || contract.NextUnallocatedEvent != 171 {
		t.Fatalf("Event170 contract allocation binding drifted: %+v", allocation)
	}
	if !contract.StrictUnknownFieldReject || !contract.CanonicalInputOrder || !contract.ContiguousRanges || !contract.FullRepositoryRegression || !contract.GoModVerify || !contract.GoVet || !contract.UTF8SecretScan || !contract.UTF16SecretScan || !contract.ReproducibleWindows || !contract.ReadOnlyHardware || !contract.SelfHostedCodeQLSARIF || !contract.NonSelfValidatingReceipt || contract.AllocationActionAuthorized {
		t.Fatal("Event170 contract validation or authority policy drifted")
	}
	if contract.WindowsRace.Classification != "DEFERRED_NO_GCC" || contract.WindowsRace.TestsExecuted || contract.WindowsRace.PassClaimed {
		t.Fatal("Event170 contract Windows race classification drifted")
	}
	if contract.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event170 contract widened development-only authority")
	}

	expectedFiles := []string{registryPath, governanceDocPath, registryTestPath, event170WorkflowPath}
	if len(contract.BoundFiles) != len(expectedFiles) {
		t.Fatalf("Event170 contract bound-file count = %d, want %d", len(contract.BoundFiles), len(expectedFiles))
	}
	for _, path := range expectedFiles {
		binding, ok := contract.BoundFiles[path]
		if !ok || !lowercaseGitSHA.MatchString(binding.GitBlobSHA) {
			t.Fatalf("missing or malformed Event170 bound file: %s", path)
		}
		if actual := gitOutput(t, root, "rev-parse", "3bc90fda2988af6972334b471b73338083f54cc5:"+path); actual != binding.GitBlobSHA {
			t.Fatalf("Event170 bound blob mismatch for %s: got %s want %s", path, binding.GitBlobSHA, actual)
		}
	}
	if contract.WorkflowGitBlobSHA != contract.BoundFiles[event170WorkflowPath].GitBlobSHA {
		t.Fatal("Event170 workflow blob is not bound consistently")
	}
	for _, raw := range []string{
		`{"unknown_contract_field":true}`,
		`{"active_allocation":{"unknown_nested":true}}`,
		`{"bound_files":{"x":{"unknown_nested":true}}`,
	} {
		var decoded event170AllocationGovernanceV2Contract
		if err := decodeStrictJSON([]byte(raw), &decoded); err == nil {
			t.Fatalf("Event170 contract unknown field was accepted: %s", raw)
		}
	}

	var receipt event170AllocationGovernanceV2Receipt
	if err := decodeStrictFile(filepath.Join(root, filepath.FromSlash(event170ReceiptPath)), &receipt); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("decode optional Event170 receipt: %v", err)
	}
	if err := decodeStrictJSON([]byte(`{"unknown_receipt_field":true}`), &event170AllocationGovernanceV2Receipt{}); err == nil {
		t.Fatal("Event170 receipt unknown field was accepted")
	}
	if err := decodeStrictJSON([]byte(`{"validation_lanes":{"windows_race":{"unknown_nested":true}}}`), &event170AllocationGovernanceV2Receipt{}); err == nil {
		t.Fatal("Event170 receipt nested validation-lane unknown field was accepted")
	}
	if receipt.SchemaVersion != "modops.event170-allocation-governance-v2-validation-receipt.v1" || receipt.Event != 170 || receipt.ParentEvent != 169 || receipt.Scope != contract.Scope || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptHeadRequiresIndependentRevalidation {
		t.Fatal("Event170 receipt identity or sequencing flags are invalid")
	}
	if !lowercaseGitSHA.MatchString(receipt.ImplementationValidationHead) || !lowercaseGitSHA.MatchString(receipt.ImplementationTreeSHA) || !lowercaseGitSHA.MatchString(receipt.WorkflowTreeSHA) || receipt.RoutingBaseHead != contract.RoutingBaseHead || receipt.WorkflowGitBlobSHA != contract.WorkflowGitBlobSHA {
		t.Fatal("Event170 receipt Git bindings are invalid")
	}
	if receipt.CanonicalPredecessorReceiptSHA != contract.CanonicalPredecessorReceiptSHA || receipt.CanonicalPredecessorTreeSHA != contract.CanonicalPredecessorTreeSHA || receipt.CanonicalPredecessorFunctionalReceiptBlobSHA != contract.CanonicalPredecessorFunctionalReceiptBlobSHA || receipt.Event169AllocationReceiptCommitSHA != contract.Event169AllocationReceiptCommitSHA || receipt.Event169AllocationReceiptBlobSHA != contract.Event169AllocationReceiptBlobSHA || receipt.Event169AcceptedHardeningReceiptCommitSHA != contract.Event169AcceptedHardeningReceiptCommitSHA || receipt.Event169AcceptedHardeningReceiptBlobSHA != contract.Event169AcceptedHardeningReceiptBlobSHA {
		t.Fatal("Event170 receipt canonical predecessor or Event169 defense-in-depth binding drifted")
	}
	if receipt.ValidationRun.WorkflowRunID <= 0 || receipt.ValidationRun.PullRequestNumber <= 0 || receipt.ValidationRun.ExactHeadQualityJobID <= 0 || receipt.ValidationRun.ReproducibleWindowsAndHardwareJobID <= 0 || receipt.ValidationRun.CodeQLSelfHostedJobID <= 0 || receipt.ValidationRun.AllRequiredJobs != "PASS" {
		t.Fatal("Event170 receipt validation run is incomplete")
	}
	if receipt.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event170 receipt widened development-only authority")
	}
	lanes := receipt.ValidationLanes
	for _, lane := range []string{lanes.ExactHeadCheckout, lanes.SchemeBIsolation, lanes.CanonicalEvent169PredecessorBinding, lanes.Event169AllocationReceiptContinuity, lanes.Event169HardeningReceiptContinuity, lanes.CanonicalFormatting, lanes.GoModVerify, lanes.FullRepositoryRegressionWithoutReceiptSkips, lanes.UTF8SecretScan, lanes.UTF16SecretScan, lanes.Event170MachineAllocationSemantics, lanes.Legacy30005000ScaleContinuity, lanes.GoVet, lanes.ReproducibleWindowsRuntimeIdentity, lanes.ReadOnlyHardwareValidation, lanes.SelfHostedCodeQLSARIF} {
		if lane != "PASS" {
			t.Fatal("Event170 receipt validation lane is not PASS")
		}
	}
	if lanes.WindowsRace.Classification != "DEFERRED_NO_GCC" || lanes.WindowsRace.TestsExecuted || lanes.WindowsRace.PassClaimed {
		t.Fatal("Event170 receipt Windows race lane is untruthful")
	}
	receiptExpectedFiles := []string{registryPath, governanceDocPath, registryTestPath, event170ContractPath, event170WorkflowPath}
	if len(receipt.BoundFiles) != len(receiptExpectedFiles) {
		t.Fatal("Event170 receipt bound-file cardinality is invalid")
	}
	for _, path := range receiptExpectedFiles {
		binding, ok := receipt.BoundFiles[path]
		if !ok || !lowercaseGitSHA.MatchString(binding.GitBlobSHA) || binding.GitBlobSHA != gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":"+path) {
			t.Fatalf("Event170 receipt bound blob is invalid: %s", path)
		}
	}
	if tree := gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+"^{tree}"); tree != receipt.ImplementationTreeSHA {
		t.Fatal("Event170 receipt implementation tree mismatch")
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receipt.ImplementationValidationHead))
	if len(parents) != 2 || parents[1] != receipt.RoutingBaseHead {
		t.Fatal("Event170 receipt implementation parent is not routing head")
	}
	touching := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event170ReceiptPath))
	if len(touching) != 1 {
		t.Fatal("Event170 receipt must have exactly one immutable introduction")
	}
	receiptCommit := touching[0]
	parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != receipt.ImplementationValidationHead {
		t.Fatal("Event170 receipt parent is not the implementation head")
	}
	if changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationValidationHead, receiptCommit)); len(changed) != 1 || changed[0] != event170ReceiptPath {
		t.Fatal("Event170 receipt must be receipt-only")
	}
	workflowTree := gitOutput(t, root, "rev-parse", receipt.RoutingBaseHead+":.github/workflows")
	if workflowTree != receipt.WorkflowTreeSHA || workflowTree != gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":.github/workflows") || workflowTree != gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") {
		t.Fatal("Event170 receipt workflow tree continuity failed")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
	if gitOutput(t, root, "rev-parse", "HEAD:"+event170ReceiptPath) != gitOutput(t, root, "rev-parse", receiptCommit+":"+event170ReceiptPath) {
		t.Fatal("Event170 receipt bytes changed after introduction")
	}
}

func TestEvent171PolicyDecisionAllocationContractPolicyCheckpointAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	const (
		predecessor              = "7796d1e00812a790096d7d942535b8d9ec2923e7"
		predecessorTree          = "fc8996188739fcbf62efde39e9489e21825b6896"
		predecessorBlob          = "719f9ebf9ee276cefc62306f824d7502a88f6d32"
		predecessorHash          = "79daf2691fa2dce5de80ef99dcfe5551b61ea2e956d72ad20108f0c7f306154e"
		routingHead              = "d9534fad5297dd1d33c454318fbad71d132d8ac7"
		workflowTree             = "935973f32d6a60f7f6e9a8f597298fcaef7d0af1"
		workflowBlob             = "7d4af2762effe4850cc7ca295eddf70afc5ca13f"
		allocationImplementation = "e06539328cd6609989913be61be69c98aa9cafd5"
		scope                    = "DEVELOPMENT_ONLY_EVENT171_POLICY_DECISION_ALLOCATION_V1"
	)
	artifactSpecs := []struct {
		path   string
		schema string
	}{
		{event171ContractPath, "modops.event171-policy-decision-allocation-v1-contract.v1"},
		{event171PolicyPath, "modops.event171-policy-decision-allocation-v1-policy.v1"},
		{event171CheckpointPath, "modops.event171-policy-decision-allocation-v1-validation-request.v1"},
	}
	expectedBindings := []string{registryPath, governanceDocPath, registryTestPath, event171WorkflowPath, event170FunctionalReceiptPath, event170HardeningReceiptPath, event171ReadinessReceiptPath, event171ReadinessContractPath, event171ReadinessTestPath, event171ReadinessHardeningReceiptPath}
	for _, spec := range artifactSpecs {
		t.Run(spec.path, func(t *testing.T) {
			var artifact event171PolicyDecisionAllocationArtifact
			strictJSONFile(t, filepath.Join(root, filepath.FromSlash(spec.path)), &artifact)
			if artifact.SchemaVersion != spec.schema || artifact.Event != 171 || artifact.ParentEvent != 170 || artifact.Scope != scope || !artifact.DevelopmentOnly || !artifact.PlanningOnly || artifact.ProductionScopeIncluded {
				t.Fatalf("Event171 allocation artifact identity drifted: %+v", artifact)
			}
			if artifact.CanonicalPredecessorReceiptSHA != predecessor || artifact.CanonicalPredecessorTreeSHA != predecessorTree || artifact.CanonicalPredecessorParentSHA != "74dc0b9c34abb61f4ac776c4224afea18e65d2bb" || artifact.CanonicalPredecessorReceiptPath != event171ReadinessHardeningReceiptPath || artifact.CanonicalPredecessorReceiptBlobSHA != predecessorBlob || artifact.CanonicalPredecessorReceiptBytes != 3788 || artifact.CanonicalPredecessorReceiptSHA256 != predecessorHash {
				t.Fatal("Event171 allocation predecessor binding drifted")
			}
			if artifact.RoutingBaseHead != routingHead || artifact.WorkflowTreeSHA != workflowTree || artifact.WorkflowGitBlobSHA != workflowBlob || artifact.RegistryPath != registryPath || artifact.GovernanceDocumentPath != governanceDocPath || artifact.RegistryTestPath != registryTestPath || artifact.WorkflowPath != event171WorkflowPath {
				t.Fatal("Event171 allocation routing or path binding drifted")
			}
			allocation := artifact.ActiveAllocation
			if artifact.LatestIndependentlyValidatedEventMustBe != 170 || artifact.HistoricalLastEventMustBe != 170 || allocation.TrackID != "event171-runtime-operational-execution-policy-decision" || allocation.FirstEvent != 171 || allocation.LastEvent != 171 || artifact.NextUnallocatedEvent != 172 {
				t.Fatalf("Event171 allocation semantics drifted: %+v", artifact)
			}
			if !artifact.DuplicateKeyRejectionRequired || !artifact.StrictUnknownFieldRejectionRequired || !artifact.CanonicalInputOrderRequired || !artifact.ContiguousRangesRequired || !artifact.FullRepositoryRegressionRequired || !artifact.GoModVerifyRequired || !artifact.GoVetRequired || !artifact.UTF8SecretScanRequired || !artifact.UTF16SecretScanRequired || !artifact.ReproducibleWindowsRequired || !artifact.ReadOnlyHardwareRequired || !artifact.SelfHostedCodeQLSARIFRequired || !artifact.NonSelfValidatingReceiptRequired || artifact.AllocationActionAuthorized {
				t.Fatal("Event171 allocation validation or authority policy drifted")
			}
			if artifact.WindowsRace.Classification != "DEFERRED_NO_GCC" || artifact.WindowsRace.TestsExecuted || artifact.WindowsRace.PassClaimed || artifact.SafetyBoundary.anyAuthorized() {
				t.Fatal("Event171 allocation safety or race boundary drifted")
			}
			binding := artifact.ReceiptBinding
			if binding.ReceiptPath != event171ReceiptPath || !binding.ReceiptMayNotBindItself || !binding.ImplementationEvidenceBoundToPreReceiptHead || !binding.IndependentReceiptHeadRevalidationRequired {
				t.Fatal("Event171 allocation receipt binding policy drifted")
			}
			if len(artifact.BoundFiles) != len(expectedBindings) {
				t.Fatalf("Event171 allocation bound-file count = %d", len(artifact.BoundFiles))
			}
			for _, path := range expectedBindings {
				bound, ok := artifact.BoundFiles[path]
				if !ok || !lowercaseGitSHA.MatchString(bound.GitBlobSHA) || gitOutput(t, root, "rev-parse", allocationImplementation+":"+path) != bound.GitBlobSHA {
					t.Fatalf("Event171 allocation historical bound blob drifted: %s", path)
				}
			}
		})
	}
	for _, raw := range []string{
		`{"unknown":true}`,
		`{"active_allocation":{"unknown":true}}`,
		`{"bound_files":{"x":{"unknown":true}}}`,
		`{"event":171,"event":172}`,
	} {
		var artifact event171PolicyDecisionAllocationArtifact
		if err := decodeStrictJSON([]byte(raw), &artifact); err == nil {
			t.Fatalf("Event171 allocation artifact accepted noncanonical JSON: %s", raw)
		}
	}
	if gitOutput(t, root, "rev-parse", predecessor+"^{tree}") != predecessorTree || gitOutput(t, root, "rev-parse", predecessor+"^") != "74dc0b9c34abb61f4ac776c4224afea18e65d2bb" || gitOutput(t, root, "rev-parse", predecessor+":"+event171ReadinessHardeningReceiptPath) != predecessorBlob {
		t.Fatal("Event171 readiness hardening predecessor Git object identity drifted")
	}
	predecessorBytes, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event171ReadinessHardeningReceiptPath)))
	if err != nil || len(predecessorBytes) != 3788 || fmt.Sprintf("%x", sha256.Sum256(predecessorBytes)) != predecessorHash {
		t.Fatal("Event171 readiness hardening predecessor receipt bytes drifted")
	}
	if gitOutput(t, root, "rev-parse", "74dc0b9c34abb61f4ac776c4224afea18e65d2bb^") != "16f9fb6e7c1839ee21d66e273ec1e168ca95d8c9" || gitOutput(t, root, "rev-parse", "16f9fb6e7c1839ee21d66e273ec1e168ca95d8c9^") != "cc86c29252da88c4e5cd19e586fa6ac87035c489" || gitOutput(t, root, "rev-parse", "cc86c29252da88c4e5cd19e586fa6ac87035c489:"+event171ReadinessReceiptPath) != "a08a9111d87f133c7eb5d590273db8f22cd14975" {
		t.Fatal("Event171 readiness hardening ancestry or canonical readiness receipt drifted")
	}
	if gitOutput(t, root, "rev-parse", "181611fd2e3be82d89a7ea1f38de1c245a5e88df:"+event170FunctionalReceiptPath) != "20ea5a0a2fdefac93b127a02b92adf1263b945c3" || gitOutput(t, root, "rev-parse", "ff5be49d21df1e15570eea859fce5a0451776f7c:"+event170HardeningReceiptPath) != "a451d6eb45b17903d95866a67570bb0a02d4dd0d" {
		t.Fatal("Event170 functional or hardening receipt binding drifted")
	}
	if gitOutput(t, root, "rev-parse", routingHead+"^") != predecessor || gitOutput(t, root, "rev-parse", routingHead+":"+event171WorkflowPath) != workflowBlob || gitOutput(t, root, "rev-parse", routingHead+":.github/workflows") != workflowTree {
		t.Fatal("Event171 allocation route topology drifted")
	}
	routeDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predecessor, routingHead))
	if len(routeDelta) != 1 || routeDelta[0] != event171WorkflowPath {
		t.Fatalf("Event171 allocation route is not workflow-only: %v", routeDelta)
	}

	var receipt event171PolicyDecisionAllocationReceipt
	if err := decodeStrictFile(filepath.Join(root, filepath.FromSlash(event171ReceiptPath)), &receipt); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("decode optional Event171 allocation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event171-policy-decision-allocation-v1-validation-receipt.v1" || receipt.Event != 171 || receipt.ParentEvent != 170 || receipt.Scope != scope || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptHeadRequiresIndependentRevalidation {
		t.Fatal("Event171 allocation receipt identity or sequencing drifted")
	}
	if receipt.RoutingBaseHead != routingHead || receipt.WorkflowTreeSHA != workflowTree || receipt.WorkflowGitBlobSHA != workflowBlob || receipt.CanonicalPredecessorReceiptSHA != predecessor || receipt.CanonicalPredecessorTreeSHA != predecessorTree || receipt.CanonicalPredecessorReceiptBlobSHA != predecessorBlob || receipt.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event171 allocation receipt immutable evidence drifted")
	}
	if receipt.ImplementationValidationHead != allocationImplementation || !lowercaseGitSHA.MatchString(receipt.ImplementationTreeSHA) || receipt.ValidationRun.WorkflowRunID <= 0 || receipt.ValidationRun.PullRequestNumber <= 0 || receipt.ValidationRun.ExactHeadQualityJobID <= 0 || receipt.ValidationRun.ReproducibleWindowsAndHardwareJobID <= 0 || receipt.ValidationRun.CodeQLSelfHostedJobID <= 0 || receipt.ValidationRun.AllRequiredJobs != "PASS" {
		t.Fatal("Event171 allocation receipt run or Git evidence incomplete")
	}
	passLanes := []string{"exact_head_checkout", "scheme_b_isolation", "event170_v6_receipt_continuity", "event171_readiness_receipt_continuity", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event171_machine_allocation_semantics", "event166_receipt_descendant_continuity", "event167_receipt_descendant_continuity", "event168_receipt_descendant_continuity", "event169_receipt_descendant_continuity", "event170_receipt_descendant_continuity", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"}
	for _, lane := range passLanes {
		if value, ok := receipt.ValidationLanes[lane].(string); !ok || value != "PASS" {
			t.Fatalf("Event171 allocation receipt lane %s is not PASS", lane)
		}
	}
	if receipt.ValidationLanes["windows_race"] != "DEFERRED_NO_GCC" || receipt.ValidationLanes["windows_race_tests_executed"] != false || receipt.ValidationLanes["windows_race_pass_claimed"] != false {
		t.Fatal("Event171 allocation receipt Windows race evidence is untruthful")
	}
	if binding := receipt.ReceiptBinding; binding.ReceiptPath != event171ReceiptPath || !binding.ReceiptMayNotBindItself || !binding.ImplementationEvidenceBoundToPreReceiptHead || !binding.IndependentReceiptHeadRevalidationRequired {
		t.Fatal("Event171 allocation receipt self-binding policy drifted")
	}
	receiptBindings := []string{registryPath, governanceDocPath, registryTestPath, event171ContractPath, event171PolicyPath, event171CheckpointPath, event171WorkflowPath, event170FunctionalReceiptPath, event170HardeningReceiptPath, event171ReadinessReceiptPath, event171ReadinessContractPath, event171ReadinessTestPath, event171ReadinessHardeningReceiptPath}
	if len(receipt.BoundFiles) != len(receiptBindings) {
		t.Fatalf("Event171 allocation receipt bound-file count = %d", len(receipt.BoundFiles))
	}
	for _, path := range receiptBindings {
		bound, ok := receipt.BoundFiles[path]
		if !ok || !lowercaseGitSHA.MatchString(bound.GitBlobSHA) || gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+":"+path) != bound.GitBlobSHA {
			t.Fatalf("Event171 allocation receipt bound blob drifted: %s", path)
		}
	}
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receipt.ImplementationValidationHead))
	if len(implementationParents) != 2 || implementationParents[1] != routingHead || gitOutput(t, root, "rev-parse", receipt.ImplementationValidationHead+"^{tree}") != receipt.ImplementationTreeSHA {
		t.Fatal("Event171 allocation implementation topology drifted")
	}
	implementationDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routingHead, receipt.ImplementationValidationHead))
	for _, path := range []string{registryPath, governanceDocPath, registryTestPath, event171ContractPath, event171PolicyPath, event171CheckpointPath} {
		if !contains(implementationDelta, path) {
			t.Fatalf("Event171 allocation implementation missing %s", path)
		}
	}
	if len(implementationDelta) != 6 {
		t.Fatalf("Event171 allocation implementation changed %d paths", len(implementationDelta))
	}
	introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event171ReceiptPath))
	if len(introductions) != 1 {
		t.Fatalf("Event171 allocation receipt introductions: %v", introductions)
	}
	receiptCommit := introductions[0]
	receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(receiptParents) != 2 || receiptParents[1] != receipt.ImplementationValidationHead {
		t.Fatal("Event171 allocation receipt parent drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationValidationHead, receiptCommit)); len(delta) != 1 || delta[0] != event171ReceiptPath {
		t.Fatalf("Event171 allocation receipt is not receipt-only: %v", delta)
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
	if gitOutput(t, root, "rev-parse", receiptCommit+":"+event171ReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event171ReceiptPath) {
		t.Fatal("Event171 allocation receipt bytes changed after introduction")
	}
}

func contains(values []string, target string) bool {
	for _, value := range values {
		if value == target {
			return true
		}
	}
	return false
}

func validateAllocations(allocations []eventAllocation, historicalLast int) error {
	if len(allocations) == 0 {
		return errors.New("at least one active allocation is required")
	}
	seenTracks := make(map[string]struct{}, len(allocations))
	previousLast := historicalLast
	for _, allocation := range allocations {
		if allocation.TrackID != strings.TrimSpace(allocation.TrackID) || !canonicalTrackID.MatchString(allocation.TrackID) {
			return fmt.Errorf("invalid canonical event track %q", allocation.TrackID)
		}
		if allocation.FirstEvent <= historicalLast || allocation.LastEvent < allocation.FirstEvent || allocation.FirstEvent != previousLast+1 {
			return fmt.Errorf("noncanonical, historical, overlapping, or noncontiguous allocation: %+v", allocation)
		}
		if _, exists := seenTracks[allocation.TrackID]; exists {
			return fmt.Errorf("duplicate event track %q", allocation.TrackID)
		}
		seenTracks[allocation.TrackID] = struct{}{}
		previousLast = allocation.LastEvent
	}
	return nil
}

func validateNextUnallocatedEvent(registry projectEventRegistry) error {
	if len(registry.ActiveAllocations) == 0 {
		return errors.New("next unallocated event requires an active allocation")
	}
	if next := registry.ActiveAllocations[len(registry.ActiveAllocations)-1].LastEvent + 1; registry.NextUnallocatedEvent != next {
		return fmt.Errorf("next unallocated event = %d, want %d", registry.NextUnallocatedEvent, next)
	}
	return nil
}

func (boundary safetyBoundary) anyAuthorized() bool {
	return boundary.AutomaticMODDeletionAuthorized || boundary.CloudAutomaticInvocationAuthorized ||
		boundary.ConfigOrDriverWriteAuthorized || boundary.Event182Authorized || boundary.FilesystemMutationAuthorized ||
		boundary.FormalProfileWriteAuthorized || boundary.GameOrMO2AccessAuthorized || boundary.GameOrMO2ExecutionAuthorized ||
		boundary.InstallationAuthorized || boundary.LOOTOrLoadOrderApplyAuthorized || boundary.MODActivationAuthorized ||
		boundary.OperationalCapacityAuthorized || boundary.ProcessTerminationAuthorized || boundary.ProductionMergeAuthorized ||
		boundary.PublicReleaseAuthorized || boundary.RuntimeActionAuthorized || boundary.RuntimeCaptureAuthorized ||
		boundary.RuntimeInputAuthorized || boundary.RuntimeLaunchAuthorized || boundary.RuntimeOperationalAuthorized ||
		boundary.SaveOrCosaveWriteAuthorized || boundary.ShaderOrPostprocessAuthorized || boundary.SKSELaunchAuthorized ||
		boundary.SourcePromotionAuthorized
}

func repositoryRoot(t *testing.T) string {
	t.Helper()
	root, err := filepath.Abs(filepath.Join("..", ".."))
	if err != nil {
		t.Fatalf("resolve repository root: %v", err)
	}
	return root
}

func strictJSONFile(t *testing.T, path string, destination any) {
	t.Helper()
	if err := decodeStrictFile(path, destination); err != nil {
		t.Fatalf("decode %s: %v", path, err)
	}
}

func decodeStrictFile(path string, destination any) error {
	raw, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	return decodeStrictJSON(raw, destination)
}

func decodeStrictJSON(raw []byte, destination any) error {
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		return err
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(destination); err != nil {
		return err
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		return fmt.Errorf("trailing JSON content: %w", err)
	}
	return nil
}

func rejectDuplicateJSONKeys(raw []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(raw))
	var visitValue func() error
	visitValue = func() error {
		token, err := decoder.Token()
		if err != nil {
			return err
		}
		delimiter, structured := token.(json.Delim)
		if !structured {
			return nil
		}
		switch delimiter {
		case '{':
			seen := map[string]struct{}{}
			for decoder.More() {
				keyToken, err := decoder.Token()
				if err != nil {
					return err
				}
				key, ok := keyToken.(string)
				if !ok {
					return errors.New("JSON object key is not a string")
				}
				if _, duplicate := seen[key]; duplicate {
					return fmt.Errorf("duplicate JSON object key %q", key)
				}
				seen[key] = struct{}{}
				if err := visitValue(); err != nil {
					return err
				}
			}
			closing, err := decoder.Token()
			if err != nil || closing != json.Delim('}') {
				return errors.New("unterminated JSON object")
			}
		case '[':
			for decoder.More() {
				if err := visitValue(); err != nil {
					return err
				}
			}
			closing, err := decoder.Token()
			if err != nil || closing != json.Delim(']') {
				return errors.New("unterminated JSON array")
			}
		default:
			return fmt.Errorf("unexpected JSON delimiter %q", delimiter)
		}
		return nil
	}
	if err := visitValue(); err != nil {
		return err
	}
	if _, err := decoder.Token(); err != io.EOF {
		return errors.New("trailing JSON value")
	}
	return nil
}

func gitOutput(t *testing.T, root string, arguments ...string) string {
	t.Helper()
	commandArguments := append([]string{"-C", root}, arguments...)
	output, err := exec.Command("git", commandArguments...).CombinedOutput()
	if err != nil {
		t.Fatalf("git %s failed: %v\n%s", strings.Join(arguments, " "), err, output)
	}
	return strings.TrimSpace(string(output))
}

func nonEmptyLines(value string) []string {
	var lines []string
	for _, line := range strings.Split(strings.ReplaceAll(value, "\r\n", "\n"), "\n") {
		if trimmed := strings.TrimSpace(line); trimmed != "" {
			lines = append(lines, filepath.ToSlash(trimmed))
		}
	}
	return lines
}
