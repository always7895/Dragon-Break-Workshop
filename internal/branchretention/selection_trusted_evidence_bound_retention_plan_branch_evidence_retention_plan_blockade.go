package branchretention

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/retentionplan"
)

const SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeSchemaVersion = "modops.post-event181-branch-evidence-retention-plan-selection-trusted-evidence-bound-retention-plan-blockade.v1"

const SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeReason = "NO_EXPLICIT_FRESH_BRANCH_CANDIDATE_OR_GIT_REF_OR_COMMIT_TREE_OR_PR_OR_WORKFLOW_OR_RECEIPT_DEPENDENCY_OR_LOCAL_COMMIT_OR_SUPERSEDED_STATUS_OR_EXPORT_OR_ROLLBACK_EVIDENCE_INGESTION_OR_BRANCH_RETENTION_CLASSIFICATION_OR_DELETION_CANDIDATE_OR_PLAN_BUILD_OR_EMISSION_OR_BRANCH_DELETION_AUTHORITY"

type SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeInputs struct {
	EvidenceBoundRetentionPlanBlockade retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade
}

type SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade struct {
	SchemaVersion                                          string `json:"schema_version"`
	EvidenceBoundRetentionPlanBlockadeBindingSHA256        string `json:"evidence_bound_retention_plan_blockade_binding_sha256"`
	WorkProductEvidenceIndexBlockadeBindingSHA256          string `json:"work_product_evidence_index_blockade_binding_sha256"`
	OperationalControlPlaneKernelBlockadeBindingSHA256     string `json:"operational_control_plane_kernel_blockade_binding_sha256"`
	ManifestEvaluationUnix                                 int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                           int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                                        bool   `json:"development_only"`
	PlanningOnly                                           bool   `json:"planning_only"`
	ReadOnly                                               bool   `json:"read_only"`
	Blocked                                                bool   `json:"blocked"`
	BlockReason                                            string `json:"block_reason"`
	BranchCandidateEvidenceIngestionAuthorized             bool   `json:"branch_candidate_evidence_ingestion_authorized"`
	GitRefEnumerationAuthorized                            bool   `json:"git_ref_enumeration_authorized"`
	GitCommitTreeIdentityReadAuthorized                    bool   `json:"git_commit_tree_identity_read_authorized"`
	DefaultBranchStatusReadAuthorized                      bool   `json:"default_branch_status_read_authorized"`
	PullRequestStatusReadAuthorized                        bool   `json:"pull_request_status_read_authorized"`
	WorkflowStatusReadAuthorized                           bool   `json:"workflow_status_read_authorized"`
	ReceiptIntroductionCountingAuthorized                  bool   `json:"receipt_introduction_counting_authorized"`
	DescendantReceiptDependencyAnalysisAuthorized          bool   `json:"descendant_receipt_dependency_analysis_authorized"`
	ActiveDependentRefAnalysisAuthorized                   bool   `json:"active_dependent_ref_analysis_authorized"`
	UnpushedLocalCommitDetectionAuthorized                 bool   `json:"unpushed_local_commit_detection_authorized"`
	SupersededStatusIngestionAuthorized                    bool   `json:"superseded_status_ingestion_authorized"`
	ExactRefRevalidationAuthorized                         bool   `json:"exact_ref_revalidation_authorized"`
	AncestryRevalidationAuthorized                         bool   `json:"ancestry_revalidation_authorized"`
	ReceiptDependencyRevalidationAuthorized                bool   `json:"receipt_dependency_revalidation_authorized"`
	ExportEvidenceIngestionAuthorized                      bool   `json:"export_evidence_ingestion_authorized"`
	RollbackEvidenceIngestionAuthorized                    bool   `json:"rollback_evidence_ingestion_authorized"`
	BranchRetentionClassificationAuthorized                bool   `json:"branch_retention_classification_authorized"`
	ProtectedEvidenceClassificationAuthorized              bool   `json:"protected_evidence_classification_authorized"`
	ActiveDependencyClassificationAuthorized               bool   `json:"active_dependency_classification_authorized"`
	SupersededRepairClassificationAuthorized               bool   `json:"superseded_repair_classification_authorized"`
	DeletionCandidateClassificationAuthorized              bool   `json:"deletion_candidate_classification_authorized"`
	DeletionReviewEligibilityClaimAuthorized               bool   `json:"deletion_review_eligibility_claim_authorized"`
	BranchRetentionPlanBuildAuthorized                     bool   `json:"branch_retention_plan_build_authorized"`
	BranchRetentionPlanDocumentEmissionAuthorized          bool   `json:"branch_retention_plan_document_emission_authorized"`
	BranchRetentionPlanIdentityClaimAuthorized             bool   `json:"branch_retention_plan_identity_claim_authorized"`
	BranchDeletionAuthorized                               bool   `json:"branch_deletion_authorized"`
	BranchDeletionExecuted                                 bool   `json:"branch_deletion_executed"`
	RetentionInputDocumentIngestionAuthorized              bool   `json:"retention_input_document_ingestion_authorized"`
	WorkProductEvidenceInputDocumentIngestionAuthorized    bool   `json:"work_product_evidence_input_document_ingestion_authorized"`
	WorkProductEvidenceIndexDocumentIngestionAuthorized    bool   `json:"work_product_evidence_index_document_ingestion_authorized"`
	StableControlDocumentReadAuthorized                    bool   `json:"stable_control_document_read_authorized"`
	WorkProductEvidenceIndexRebuildAuthorized              bool   `json:"work_product_evidence_index_rebuild_authorized"`
	ExactWorkProductEvidenceIndexMatchValidationAuthorized bool   `json:"exact_work_product_evidence_index_match_validation_authorized"`
	ArtifactIdentityValidationAuthorized                   bool   `json:"artifact_identity_validation_authorized"`
	WorkProductEvidenceBindingValidationAuthorized         bool   `json:"work_product_evidence_binding_validation_authorized"`
	EvidenceSubjectBindingValidationAuthorized             bool   `json:"evidence_subject_binding_validation_authorized"`
	InstalledStateEvidenceValidationAuthorized             bool   `json:"installed_state_evidence_validation_authorized"`
	ReplacementCoverageEvidenceValidationAuthorized        bool   `json:"replacement_coverage_evidence_validation_authorized"`
	RollbackEvidenceValidationAuthorized                   bool   `json:"rollback_evidence_validation_authorized"`
	ModsetFreezeEvidenceValidationAuthorized               bool   `json:"modset_freeze_evidence_validation_authorized"`
	SemanticEvidenceIngestionAuthorized                    bool   `json:"semantic_evidence_ingestion_authorized"`
	SemanticEvidenceTypingAuthorized                       bool   `json:"semantic_evidence_typing_authorized"`
	RetentionClassificationAuthorized                      bool   `json:"retention_classification_authorized"`
	SafeToDeleteClassificationAuthorized                   bool   `json:"safe_to_delete_classification_authorized"`
	ImmediatePreDeleteRevalidationClassificationAuthorized bool   `json:"immediate_pre_delete_revalidation_classification_authorized"`
	CompleteArtifactAccountingAuthorized                   bool   `json:"complete_artifact_accounting_authorized"`
	RetentionCountsCalculationAuthorized                   bool   `json:"retention_counts_calculation_authorized"`
	RetentionPlanBuildAuthorized                           bool   `json:"retention_plan_build_authorized"`
	RetentionPlanDocumentEmissionAuthorized                bool   `json:"retention_plan_document_emission_authorized"`
	RetentionPlanIdentityClaimAuthorized                   bool   `json:"retention_plan_identity_claim_authorized"`
	RetentionAdmissionBuildAuthorized                      bool   `json:"retention_admission_build_authorized"`
	RetentionAdmissionDocumentEmissionAuthorized           bool   `json:"retention_admission_document_emission_authorized"`
	RetentionAdmissionIdentityClaimAuthorized              bool   `json:"retention_admission_identity_claim_authorized"`
	DeletionAuthorized                                     bool   `json:"deletion_authorized"`
	FilesystemReadsAuthorized                              bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                             bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                                bool   `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                                 bool   `json:"network_calls_authorized"`
	GameOrMO2AccessAuthorized                              bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                           bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                                   bool   `json:"skse_launch_authorized"`
	RuntimeActionAuthorized                                bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                               bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                                 bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                                bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized                  bool   `json:"runtime_operational_execution_authorized"`
	FilesystemMutationAuthorized                           bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized                          bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                            bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                                 bool   `json:"installation_authorized"`
	ModActivationAuthorized                                bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized                         bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                                    bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                               bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                           bool   `json:"formal_profile_write_authorized"`
	OperationalCapacityConsumptionAuthorized               bool   `json:"operational_capacity_consumption_authorized"`
	ProcessTerminationAuthorized                           bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized                 bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized                     bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                                     bool   `json:"event182_authorized"`
	ProductionMergeAuthorized                              bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                                bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                              bool   `json:"source_promotion_authorized"`
	BindingSHA256                                          string `json:"binding_sha256"`
}

func BuildSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade(inputs SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeInputs) (SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade, error) {
	if err := validateSelectionTrustedEvidenceBoundRetentionPlanBlockadePrerequisite(inputs.EvidenceBoundRetentionPlanBlockade); err != nil {
		return SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade{}, fmt.Errorf("selection-trusted evidence-bound retention-plan blockade prerequisite: %w", err)
	}
	upstream := inputs.EvidenceBoundRetentionPlanBlockade
	result := SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade{
		SchemaVersion: SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeSchemaVersion,
		EvidenceBoundRetentionPlanBlockadeBindingSHA256:    upstream.BindingSHA256,
		WorkProductEvidenceIndexBlockadeBindingSHA256:      upstream.WorkProductEvidenceIndexBlockadeBindingSHA256,
		OperationalControlPlaneKernelBlockadeBindingSHA256: upstream.OperationalControlPlaneKernelBlockadeBindingSHA256,
		ManifestEvaluationUnix:                             upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:                       upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                                    true,
		PlanningOnly:                                       true,
		ReadOnly:                                           true,
		Blocked:                                            true,
		BlockReason:                                        SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade(result SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade, inputs SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeInputs) error {
	expected, err := BuildSelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != selectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeReason ||
		selectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted evidence-bound retention-plan branch-evidence-retention-plan blockade identity or authority drifted")
	}
	return nil
}

func validateSelectionTrustedEvidenceBoundRetentionPlanBlockadePrerequisite(result retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade) error {
	if result.SchemaVersion != retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != branchEvidenceRetentionPlanPrerequisiteIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("evidence-bound retention-plan blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !selectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanValidUpperHex64(field.String()) {
				return fmt.Errorf("evidence-bound retention-plan blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("evidence-bound retention-plan blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func selectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanAuthorityOpen(result SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade) bool {
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() != reflect.Bool {
			continue
		}
		name := typeOf.Field(index).Name
		if name != "DevelopmentOnly" && name != "PlanningOnly" && name != "ReadOnly" && name != "Blocked" && value.Field(index).Bool() {
			return true
		}
	}
	return false
}

func branchEvidenceRetentionPlanPrerequisiteIdentity(result retentionplan.SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockadeIdentity(result SelectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedEvidenceBoundRetentionPlanBranchEvidenceRetentionPlanValidUpperHex64(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, character := range value {
		if !((character >= '0' && character <= '9') || (character >= 'A' && character <= 'F')) {
			return false
		}
	}
	return true
}
