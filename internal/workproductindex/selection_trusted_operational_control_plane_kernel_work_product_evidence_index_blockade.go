package workproductindex

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/controlplanekernel"
)

const SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeSchemaVersion = "modops.post-event181-work-product-evidence-index-selection-trusted-operational-control-plane-kernel-blockade.v1"

const SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeReason = "NO_EXPLICIT_FRESH_WORK_PRODUCT_EVIDENCE_INDEX_OR_INPUT_DOCUMENT_INGESTION_OR_WORK_PRODUCT_OR_EVIDENCE_IDENTITY_OR_SUBJECT_BINDING_OR_HOT_COLD_TIER_OR_RETENTION_OR_RESTORE_PROOF_OR_REFERENCE_RESOLUTION_OR_ORPHAN_EVALUATION_OR_STATUS_CLASSIFICATION_OR_AGGREGATE_CALCULATION_OR_MANIFEST_OR_HANDOFF_OR_INDEX_BUILD_OR_EMISSION_OR_IDENTITY_CLAIM_AUTHORITY"

type SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeInputs struct {
	OperationalControlPlaneKernelBlockade controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade
}

type SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade struct {
	SchemaVersion                                                      string `json:"schema_version"`
	OperationalControlPlaneKernelBlockadeBindingSHA256                 string `json:"operational_control_plane_kernel_blockade_binding_sha256"`
	VerifiedMasterSourceSetBlockadeBindingSHA256                       string `json:"verified_master_source_set_blockade_binding_sha256"`
	TransitiveMasterSourceVerificationBlockadeBindingSHA256            string `json:"transitive_master_source_verification_blockade_binding_sha256"`
	TransitiveMasterSourceBindingBlockadeBindingSHA256                 string `json:"transitive_master_source_binding_blockade_binding_sha256"`
	TransitiveMasterRequirementsBlockadeBindingSHA256                  string `json:"transitive_master_requirements_blockade_binding_sha256"`
	TransitiveMasterReviewBlockadeBindingSHA256                        string `json:"transitive_master_review_blockade_binding_sha256"`
	ExternalMasterDependencyFrontierBlockadeBindingSHA256              string `json:"external_master_dependency_frontier_blockade_binding_sha256"`
	ExternalMasterSourceVerificationBlockadeBindingSHA256              string `json:"external_master_source_verification_blockade_binding_sha256"`
	ExternalMasterSourceBindingBlockadeBindingSHA256                   string `json:"external_master_source_binding_blockade_binding_sha256"`
	ExternalMasterRequirementsBlockadeBindingSHA256                    string `json:"external_master_requirements_blockade_binding_sha256"`
	ExternalMasterReviewBlockadeBindingSHA256                          string `json:"external_master_review_blockade_binding_sha256"`
	PluginDependencySurfaceBlockadeBindingSHA256                       string `json:"plugin_dependency_surface_blockade_binding_sha256"`
	MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256               string `json:"materialized_runtime_surface_audit_blockade_binding_sha256"`
	SelectionTrustedPlanBindingSHA256                                  string `json:"selection_trusted_plan_binding_sha256"`
	AdaptiveTrustedPlanBindingSHA256                                   string `json:"adaptive_trusted_plan_binding_sha256"`
	SelectionTrustedManifestBindingSHA256                              string `json:"selection_trusted_manifest_binding_sha256"`
	AdaptiveManifestBindingSHA256                                      string `json:"adaptive_manifest_binding_sha256"`
	FileSelectionEvidenceTrustBindingSHA256                            string `json:"file_selection_evidence_trust_binding_sha256"`
	LinkResolutionTrustBindingSHA256                                   string `json:"link_resolution_trust_binding_sha256"`
	DownloadPlanDocumentSHA256                                         string `json:"download_plan_document_sha256"`
	DownloadPlanSHA256                                                 string `json:"download_plan_sha256"`
	ManifestEvaluationUnix                                             int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                                       int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                                                    bool   `json:"development_only"`
	PlanningOnly                                                       bool   `json:"planning_only"`
	ReadOnly                                                           bool   `json:"read_only"`
	Blocked                                                            bool   `json:"blocked"`
	BlockReason                                                        string `json:"block_reason"`
	WorkProductEvidenceInputDocumentIngestionAuthorized                bool   `json:"work_product_evidence_input_document_ingestion_authorized"`
	WorkProductIdentityValidationAuthorized                            bool   `json:"work_product_identity_validation_authorized"`
	EvidenceIdentityValidationAuthorized                               bool   `json:"evidence_identity_validation_authorized"`
	EvidenceSubjectBindingValidationAuthorized                         bool   `json:"evidence_subject_binding_validation_authorized"`
	HotColdEvidenceTierClassificationAuthorized                        bool   `json:"hot_cold_evidence_tier_classification_authorized"`
	EvidenceRetentionValidationAuthorized                              bool   `json:"evidence_retention_validation_authorized"`
	ColdEvidenceRestoreProofValidationAuthorized                       bool   `json:"cold_evidence_restore_proof_validation_authorized"`
	EvidenceReferenceResolutionAuthorized                              bool   `json:"evidence_reference_resolution_authorized"`
	OrphanEvidenceEvaluationAuthorized                                 bool   `json:"orphan_evidence_evaluation_authorized"`
	WorkProductStatusClassificationAuthorized                          bool   `json:"work_product_status_classification_authorized"`
	AggregateByteCalculationAuthorized                                 bool   `json:"aggregate_byte_calculation_authorized"`
	HotEvidenceManifestBuildAuthorized                                 bool   `json:"hot_evidence_manifest_build_authorized"`
	ColdEvidenceManifestBuildAuthorized                                bool   `json:"cold_evidence_manifest_build_authorized"`
	EvidenceHandoffBuildAuthorized                                     bool   `json:"evidence_handoff_build_authorized"`
	EvidenceHandoffIdentityClaimAuthorized                             bool   `json:"evidence_handoff_identity_claim_authorized"`
	WorkProductEvidenceIndexBuildAuthorized                            bool   `json:"work_product_evidence_index_build_authorized"`
	WorkProductEvidenceIndexDocumentEmissionAuthorized                 bool   `json:"work_product_evidence_index_document_emission_authorized"`
	WorkProductEvidenceIndexIdentityClaimAuthorized                    bool   `json:"work_product_evidence_index_identity_claim_authorized"`
	ControlPlaneStateDocumentIngestionAuthorized                       bool   `json:"control_plane_state_document_ingestion_authorized"`
	ControlPlaneTasksDocumentIngestionAuthorized                       bool   `json:"control_plane_tasks_document_ingestion_authorized"`
	ControlPlaneOptionsValidationAuthorized                            bool   `json:"control_plane_options_validation_authorized"`
	ControlPlaneStateValidationAuthorized                              bool   `json:"control_plane_state_validation_authorized"`
	ControlPlaneTasksValidationAuthorized                              bool   `json:"control_plane_tasks_validation_authorized"`
	ControlPlaneTierSelectionAuthorized                                bool   `json:"control_plane_tier_selection_authorized"`
	ControlPlaneDispatchPlanningAuthorized                             bool   `json:"control_plane_dispatch_planning_authorized"`
	ControlPlaneReadOnlyDispatchAuthorized                             bool   `json:"control_plane_read_only_dispatch_authorized"`
	ControlPlaneMutationProposalAuthorized                             bool   `json:"control_plane_mutation_proposal_authorized"`
	ControlPlaneLeaseProposalAuthorized                                bool   `json:"control_plane_lease_proposal_authorized"`
	ControlPlaneLeaseCASAuthorized                                     bool   `json:"control_plane_lease_cas_authorized"`
	ControlPlaneFailureBudgetEvaluationAuthorized                      bool   `json:"control_plane_failure_budget_evaluation_authorized"`
	ControlPlaneDirtyScopePlanningAuthorized                           bool   `json:"control_plane_dirty_scope_planning_authorized"`
	ControlPlaneDecisionBuildAuthorized                                bool   `json:"control_plane_decision_build_authorized"`
	ControlPlaneDecisionDocumentEmissionAuthorized                     bool   `json:"control_plane_decision_document_emission_authorized"`
	ControlPlaneDecisionIdentityClaimAuthorized                        bool   `json:"control_plane_decision_identity_claim_authorized"`
	ExternalMasterSourceVerificationDocumentIngestionAuthorized        bool   `json:"external_master_source_verification_document_ingestion_authorized"`
	ExternalMasterDependencyFrontierDocumentIngestionAuthorized        bool   `json:"external_master_dependency_frontier_document_ingestion_authorized"`
	TransitiveMasterSourceVerificationDocumentIngestionAuthorized      bool   `json:"transitive_master_source_verification_document_ingestion_authorized"`
	VerifiedMasterSourceChainValidationAuthorized                      bool   `json:"verified_master_source_chain_validation_authorized"`
	VerifiedMasterSourceAggregateValidationAuthorized                  bool   `json:"verified_master_source_aggregate_validation_authorized"`
	VerifiedMasterMergeAuthorized                                      bool   `json:"verified_master_merge_authorized"`
	VerifiedMasterSourceSetBuildAuthorized                             bool   `json:"verified_master_source_set_build_authorized"`
	VerifiedMasterSourceSetDocumentEmissionAuthorized                  bool   `json:"verified_master_source_set_document_emission_authorized"`
	VerifiedMasterSourceSetIdentityClaimAuthorized                     bool   `json:"verified_master_source_set_identity_claim_authorized"`
	TransitiveMasterSourceBindingDocumentIngestionAuthorized           bool   `json:"transitive_master_source_binding_document_ingestion_authorized"`
	TransitiveMasterSourceVerificationAuthorized                       bool   `json:"transitive_master_source_verification_authorized"`
	StagingRootAccessAuthorized                                        bool   `json:"staging_root_access_authorized"`
	StagingRootPathResolutionAuthorized                                bool   `json:"staging_root_path_resolution_authorized"`
	SourcePathAndSymlinkInspectionAuthorized                           bool   `json:"source_path_and_symlink_inspection_authorized"`
	VerifiedSourceIdentityClaimAuthorized                              bool   `json:"verified_source_identity_claim_authorized"`
	TransitiveMasterSourceVerificationDocumentEmissionAuthorized       bool   `json:"transitive_master_source_verification_document_emission_authorized"`
	SourceFilesystemReadsAuthorized                                    bool   `json:"source_filesystem_reads_authorized"`
	TransitiveMasterRequirementsDocumentIngestionAuthorized            bool   `json:"transitive_master_requirements_document_ingestion_authorized"`
	TransitiveMasterSourceReviewDocumentIngestionAuthorized            bool   `json:"transitive_master_source_review_document_ingestion_authorized"`
	TransitiveMasterSourceReviewDecisionValidationAuthorized           bool   `json:"transitive_master_source_review_decision_validation_authorized"`
	ExactExternalRequirementCoverageReviewAuthorized                   bool   `json:"exact_external_requirement_coverage_review_authorized"`
	TransitiveMasterRequirementsIdentityValidationAuthorized           bool   `json:"transitive_master_requirements_identity_validation_authorized"`
	TransitiveMasterSourceIdentityValidationAuthorized                 bool   `json:"transitive_master_source_identity_validation_authorized"`
	TransitiveMasterSourceBindingVerificationLimitValidationAuthorized bool   `json:"transitive_master_source_binding_verification_limit_validation_authorized"`
	TransitiveMasterSourceBindingAuthorized                            bool   `json:"transitive_master_source_binding_authorized"`
	TransitiveMasterSourceBindingBuildAuthorized                       bool   `json:"transitive_master_source_binding_build_authorized"`
	TransitiveMasterSourceBindingDocumentEmissionAuthorized            bool   `json:"transitive_master_source_binding_document_emission_authorized"`
	StagedSourceIdentityClaimAuthorized                                bool   `json:"staged_source_identity_claim_authorized"`
	StagedSourceBytesVerificationAuthorized                            bool   `json:"staged_source_bytes_verification_authorized"`
	RawReviewRationaleSerializationAuthorized                          bool   `json:"raw_review_rationale_serialization_authorized"`
	TransitiveMasterRequirementsAuthorized                             bool   `json:"transitive_master_requirements_authorized"`
	TransitiveMasterDispositionDocumentIngestionAuthorized             bool   `json:"transitive_master_disposition_document_ingestion_authorized"`
	TransitiveMasterRequirementPartitionAuthorized                     bool   `json:"transitive_master_requirement_partition_authorized"`
	ExactTransitiveMasterDispositionCoverageRevalidationAuthorized     bool   `json:"exact_transitive_master_disposition_coverage_revalidation_authorized"`
	TransitiveMasterRequirementLimitValidationAuthorized               bool   `json:"transitive_master_requirement_limit_validation_authorized"`
	DependencySetAdmissibilityCalculationAuthorized                    bool   `json:"dependency_set_admissibility_calculation_authorized"`
	TransitiveMasterRequirementsBuildAuthorized                        bool   `json:"transitive_master_requirements_build_authorized"`
	TransitiveMasterRequirementsDocumentEmissionAuthorized             bool   `json:"transitive_master_requirements_document_emission_authorized"`
	ExternalMasterResolutionAuthorized                                 bool   `json:"external_master_resolution_authorized"`
	FilesystemReadsAuthorized                                          bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                                         bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                                            bool   `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                                             bool   `json:"network_calls_authorized"`
	GameOrMO2AccessAuthorized                                          bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                                       bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                                               bool   `json:"skse_launch_authorized"`
	RuntimeActionAuthorized                                            bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                                           bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                                             bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                                            bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized                              bool   `json:"runtime_operational_execution_authorized"`
	FilesystemMutationAuthorized                                       bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized                                      bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                                        bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                                             bool   `json:"installation_authorized"`
	ModActivationAuthorized                                            bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized                                     bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                                                bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                                           bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                                       bool   `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized                                      bool   `json:"capacity_consumption_authorized"`
	ProcessTerminationAuthorized                                       bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized                             bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized                                 bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                                                 bool   `json:"event182_authorized"`
	ProductionMergeAuthorized                                          bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                                            bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                                          bool   `json:"source_promotion_authorized"`
	BindingSHA256                                                      string `json:"binding_sha256"`
}

func BuildSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade(inputs SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeInputs) (SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade, error) {
	if err := validateSelectionTrustedOperationalControlPlaneKernelBlockadePrerequisite(inputs.OperationalControlPlaneKernelBlockade); err != nil {
		return SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade{}, fmt.Errorf("selection-trusted operational-control-plane-kernel blockade prerequisite: %w", err)
	}
	upstream := inputs.OperationalControlPlaneKernelBlockade
	result := SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade{
		SchemaVersion: SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeSchemaVersion,
		OperationalControlPlaneKernelBlockadeBindingSHA256:      upstream.BindingSHA256,
		TransitiveMasterSourceVerificationBlockadeBindingSHA256: upstream.TransitiveMasterSourceVerificationBlockadeBindingSHA256,
		VerifiedMasterSourceSetBlockadeBindingSHA256:            upstream.BindingSHA256,
		TransitiveMasterSourceBindingBlockadeBindingSHA256:      upstream.TransitiveMasterSourceBindingBlockadeBindingSHA256,
		TransitiveMasterRequirementsBlockadeBindingSHA256:       upstream.TransitiveMasterRequirementsBlockadeBindingSHA256,
		TransitiveMasterReviewBlockadeBindingSHA256:             upstream.TransitiveMasterReviewBlockadeBindingSHA256,
		ExternalMasterDependencyFrontierBlockadeBindingSHA256:   upstream.ExternalMasterDependencyFrontierBlockadeBindingSHA256,
		ExternalMasterSourceVerificationBlockadeBindingSHA256:   upstream.ExternalMasterSourceVerificationBlockadeBindingSHA256,
		ExternalMasterSourceBindingBlockadeBindingSHA256:        upstream.ExternalMasterSourceBindingBlockadeBindingSHA256,
		ExternalMasterRequirementsBlockadeBindingSHA256:         upstream.ExternalMasterRequirementsBlockadeBindingSHA256,
		ExternalMasterReviewBlockadeBindingSHA256:               upstream.ExternalMasterReviewBlockadeBindingSHA256,
		PluginDependencySurfaceBlockadeBindingSHA256:            upstream.PluginDependencySurfaceBlockadeBindingSHA256,
		MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256:    upstream.MaterializedRuntimeSurfaceAuditBlockadeBindingSHA256,
		SelectionTrustedPlanBindingSHA256:                       upstream.SelectionTrustedPlanBindingSHA256,
		AdaptiveTrustedPlanBindingSHA256:                        upstream.AdaptiveTrustedPlanBindingSHA256,
		SelectionTrustedManifestBindingSHA256:                   upstream.SelectionTrustedManifestBindingSHA256,
		AdaptiveManifestBindingSHA256:                           upstream.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256:                 upstream.FileSelectionEvidenceTrustBindingSHA256,
		LinkResolutionTrustBindingSHA256:                        upstream.LinkResolutionTrustBindingSHA256,
		DownloadPlanDocumentSHA256:                              upstream.DownloadPlanDocumentSHA256,
		DownloadPlanSHA256:                                      upstream.DownloadPlanSHA256,
		ManifestEvaluationUnix:                                  upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:                            upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                                         true,
		PlanningOnly:                                            true,
		ReadOnly:                                                true,
		Blocked:                                                 true,
		BlockReason:                                             SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade(result SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade, inputs SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeInputs) error {
	expected, err := BuildSelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != selectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeReason ||
		selectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted operational-control-plane-kernel work-product-evidence-index blockade identity or authority drifted")
	}
	return nil
}

func validateSelectionTrustedOperationalControlPlaneKernelBlockadePrerequisite(result controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade) error {
	if result.SchemaVersion != controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != workProductEvidenceIndexOperationalControlPlaneKernelPrerequisiteIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("operational-control-plane-kernel blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !selectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexValidUpperHex64(field.String()) {
				return fmt.Errorf("operational-control-plane-kernel blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("operational-control-plane-kernel blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func selectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexAuthorityOpen(result SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade) bool {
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

func workProductEvidenceIndexOperationalControlPlaneKernelPrerequisiteIdentity(result controlplanekernel.SelectionTrustedVerifiedMasterSourceSetOperationalControlPlaneKernelBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeIdentity(result SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexValidUpperHex64(value string) bool {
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
