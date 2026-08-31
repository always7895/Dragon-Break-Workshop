package materializationplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/layoutpreflight"
)

const SelectionTrustedMaterializationPlanBlockadeSchemaVersion = "modops.post-event181-materialization-plan-selection-trusted-layout-preflight-blockade.v1"

const SelectionTrustedMaterializationPlanBlockadeReason = "NO_EXPLICIT_FRESH_MATERIALIZATION_PLAN_OR_PREFLIGHT_DOCUMENT_AUTHORITY"

type SelectionTrustedMaterializationPlanBlockadeInputs struct {
	PreflightBlockade       layoutpreflight.SelectionTrustedLayoutPreflightBlockade
	PreflightBlockadeInputs layoutpreflight.SelectionTrustedLayoutPreflightBlockadeInputs
}

type SelectionTrustedMaterializationPlanBlockade struct {
	SchemaVersion                                       string `json:"schema_version"`
	LayoutPreflightBlockadeBindingSHA256                string `json:"layout_preflight_blockade_binding_sha256"`
	LayoutResolutionBlockadeBindingSHA256               string `json:"layout_resolution_blockade_binding_sha256"`
	StaticLayoutBlockadeBindingSHA256                   string `json:"static_layout_blockade_binding_sha256"`
	PayloadAdmissionBlockadeBindingSHA256               string `json:"payload_admission_blockade_binding_sha256"`
	StagedContentInventoryBindingSHA256                 string `json:"staged_content_inventory_blockade_binding_sha256"`
	StagingVerificationBindingSHA256                    string `json:"staging_verification_blockade_binding_sha256"`
	QuarantineExtractionBindingSHA256                   string `json:"quarantine_extraction_blockade_binding_sha256"`
	QuarantineVerificationBindingSHA256                 string `json:"quarantine_verification_blockade_binding_sha256"`
	DownloadExecutionBlockadeBindingSHA256              string `json:"download_execution_blockade_binding_sha256"`
	SelectionTrustedPlanBindingSHA256                   string `json:"selection_trusted_plan_binding_sha256"`
	AdaptiveTrustedPlanBindingSHA256                    string `json:"adaptive_trusted_plan_binding_sha256"`
	SelectionTrustedManifestBindingSHA256               string `json:"selection_trusted_manifest_binding_sha256"`
	AdaptiveManifestBindingSHA256                       string `json:"adaptive_manifest_binding_sha256"`
	FileSelectionEvidenceTrustBindingSHA256             string `json:"file_selection_evidence_trust_binding_sha256"`
	AcquisitionManifestDocumentSHA256                   string `json:"acquisition_manifest_document_sha256"`
	LinkResolutionTrustBindingSHA256                    string `json:"link_resolution_trust_binding_sha256"`
	LinkResolutionDocumentSHA256                        string `json:"link_resolution_document_sha256"`
	DownloadPlanDocumentSHA256                          string `json:"download_plan_document_sha256"`
	DownloadPlanSHA256                                  string `json:"download_plan_sha256"`
	ManifestEvaluationUnix                              int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                        int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                                     bool   `json:"development_only"`
	PlanningOnly                                        bool   `json:"planning_only"`
	ReadOnly                                            bool   `json:"read_only"`
	Blocked                                             bool   `json:"blocked"`
	BlockReason                                         string `json:"block_reason"`
	MaterializationPlanAuthorized                       bool   `json:"materialization_plan_authorized"`
	MaterializationPreflightDocumentIngestionAuthorized bool   `json:"materialization_preflight_document_ingestion_authorized"`
	OperationDerivationAuthorized                       bool   `json:"operation_derivation_authorized"`
	CopyOperationPlanningAuthorized                     bool   `json:"copy_operation_planning_authorized"`
	SourcePreflightRevalidationAuthorized               bool   `json:"source_preflight_revalidation_authorized"`
	MaterializationPlanDocumentEmissionAuthorized       bool   `json:"materialization_plan_document_emission_authorized"`
	LayoutPreflightAuthorized                           bool   `json:"layout_preflight_authorized"`
	LayoutResolutionDocumentIngestionAuthorized         bool   `json:"layout_resolution_document_ingestion_authorized"`
	StagingRootTraversalAuthorized                      bool   `json:"staging_root_traversal_authorized"`
	SelectedSourceIdentityReadAuthorized                bool   `json:"selected_source_identity_read_authorized"`
	StagedFileHashingAuthorized                         bool   `json:"staged_file_hashing_authorized"`
	MaterializationPreflightAuthorized                  bool   `json:"materialization_preflight_authorized"`
	StaticLayoutResolutionAuthorized                    bool   `json:"static_layout_resolution_authorized"`
	StaticLayoutManifestDocumentIngestionAuthorized     bool   `json:"static_layout_manifest_document_ingestion_authorized"`
	ResolutionReviewDocumentIngestionAuthorized         bool   `json:"resolution_review_document_ingestion_authorized"`
	PlacementResolutionAuthorized                       bool   `json:"placement_resolution_authorized"`
	OverlapResolutionAuthorized                         bool   `json:"overlap_resolution_authorized"`
	StaticLayoutManifestAuthorized                      bool   `json:"static_layout_manifest_authorized"`
	PayloadAdmissionDocumentIngestionAuthorized         bool   `json:"payload_admission_document_ingestion_authorized"`
	LayoutReviewDocumentIngestionAuthorized             bool   `json:"layout_review_document_ingestion_authorized"`
	TargetPathMappingAuthorized                         bool   `json:"target_path_mapping_authorized"`
	OverlapClassificationAuthorized                     bool   `json:"overlap_classification_authorized"`
	PayloadAdmissionAuthorized                          bool   `json:"payload_admission_authorized"`
	DispositionDocumentIngestionAuthorized              bool   `json:"disposition_document_ingestion_authorized"`
	StaticLayoutEligibilityAuthorized                   bool   `json:"static_layout_eligibility_authorized"`
	ReviewedNativePEAdmissionAuthorized                 bool   `json:"reviewed_native_pe_admission_authorized"`
	ContentDispositionAuthorized                        bool   `json:"content_disposition_authorized"`
	InventoryDocumentConsumptionAuthorized              bool   `json:"inventory_document_consumption_authorized"`
	ReviewDocumentIngestionAuthorized                   bool   `json:"review_document_ingestion_authorized"`
	ManualReviewDispositionAuthorized                   bool   `json:"manual_review_disposition_authorized"`
	StagedContentInventoryAuthorized                    bool   `json:"staged_content_inventory_authorized"`
	StagingTreeWalkAuthorized                           bool   `json:"staging_tree_walk_authorized"`
	StagedFileInspectionAuthorized                      bool   `json:"staged_file_inspection_authorized"`
	ContentClassificationAuthorized                     bool   `json:"content_classification_authorized"`
	FilesystemReadsAuthorized                           bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                          bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                             bool   `json:"provider_calls_authorized"`
	DownloadAuthorized                                  bool   `json:"download_authorized"`
	ExecutionAuthorized                                 bool   `json:"execution_authorized"`
	RuntimeActionAuthorized                             bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                            bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                              bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                             bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized               bool   `json:"runtime_operational_execution_authorized"`
	GameOrMO2AccessAuthorized                           bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                        bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                                bool   `json:"skse_launch_authorized"`
	FilesystemMutationAuthorized                        bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized                       bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                         bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                              bool   `json:"installation_authorized"`
	ModActivationAuthorized                             bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized                      bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                                 bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                            bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                        bool   `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized                       bool   `json:"capacity_consumption_authorized"`
	ProcessTerminationAuthorized                        bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized              bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized                  bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                                  bool   `json:"event182_authorized"`
	ProductionMergeAuthorized                           bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                             bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                           bool   `json:"source_promotion_authorized"`
	BindingSHA256                                       string `json:"binding_sha256"`
}

func BuildSelectionTrustedMaterializationPlanBlockade(inputs SelectionTrustedMaterializationPlanBlockadeInputs) (SelectionTrustedMaterializationPlanBlockade, error) {
	if err := layoutpreflight.ValidateSelectionTrustedLayoutPreflightBlockade(inputs.PreflightBlockade, inputs.PreflightBlockadeInputs); err != nil {
		return SelectionTrustedMaterializationPlanBlockade{}, fmt.Errorf("selection-trusted layout preflight blockade prerequisite: %w", err)
	}
	if !inputs.PreflightBlockade.Blocked || inputs.PreflightBlockade.BlockReason != layoutpreflight.SelectionTrustedLayoutPreflightBlockadeReason {
		return SelectionTrustedMaterializationPlanBlockade{}, fmt.Errorf("selection-trusted layout preflight blockade is not closed")
	}
	result := SelectionTrustedMaterializationPlanBlockade{
		SchemaVersion:                           SelectionTrustedMaterializationPlanBlockadeSchemaVersion,
		LayoutPreflightBlockadeBindingSHA256:    inputs.PreflightBlockade.BindingSHA256,
		LayoutResolutionBlockadeBindingSHA256:   inputs.PreflightBlockade.LayoutResolutionBlockadeBindingSHA256,
		StaticLayoutBlockadeBindingSHA256:       inputs.PreflightBlockade.StaticLayoutBlockadeBindingSHA256,
		PayloadAdmissionBlockadeBindingSHA256:   inputs.PreflightBlockade.PayloadAdmissionBlockadeBindingSHA256,
		StagedContentInventoryBindingSHA256:     inputs.PreflightBlockade.StagedContentInventoryBindingSHA256,
		StagingVerificationBindingSHA256:        inputs.PreflightBlockade.StagingVerificationBindingSHA256,
		QuarantineExtractionBindingSHA256:       inputs.PreflightBlockade.QuarantineExtractionBindingSHA256,
		QuarantineVerificationBindingSHA256:     inputs.PreflightBlockade.QuarantineVerificationBindingSHA256,
		DownloadExecutionBlockadeBindingSHA256:  inputs.PreflightBlockade.DownloadExecutionBlockadeBindingSHA256,
		SelectionTrustedPlanBindingSHA256:       inputs.PreflightBlockade.SelectionTrustedPlanBindingSHA256,
		AdaptiveTrustedPlanBindingSHA256:        inputs.PreflightBlockade.AdaptiveTrustedPlanBindingSHA256,
		SelectionTrustedManifestBindingSHA256:   inputs.PreflightBlockade.SelectionTrustedManifestBindingSHA256,
		AdaptiveManifestBindingSHA256:           inputs.PreflightBlockade.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256: inputs.PreflightBlockade.FileSelectionEvidenceTrustBindingSHA256,
		AcquisitionManifestDocumentSHA256:       inputs.PreflightBlockade.AcquisitionManifestDocumentSHA256,
		LinkResolutionTrustBindingSHA256:        inputs.PreflightBlockade.LinkResolutionTrustBindingSHA256,
		LinkResolutionDocumentSHA256:            inputs.PreflightBlockade.LinkResolutionDocumentSHA256,
		DownloadPlanDocumentSHA256:              inputs.PreflightBlockade.DownloadPlanDocumentSHA256,
		DownloadPlanSHA256:                      inputs.PreflightBlockade.DownloadPlanSHA256,
		ManifestEvaluationUnix:                  inputs.PreflightBlockade.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:            inputs.PreflightBlockade.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                         true,
		PlanningOnly:                            true,
		ReadOnly:                                true,
		Blocked:                                 true,
		BlockReason:                             SelectionTrustedMaterializationPlanBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedMaterializationPlanBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedMaterializationPlanBlockade(result SelectionTrustedMaterializationPlanBlockade, inputs SelectionTrustedMaterializationPlanBlockadeInputs) error {
	expected, err := BuildSelectionTrustedMaterializationPlanBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.SchemaVersion != SelectionTrustedMaterializationPlanBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != selectionTrustedMaterializationPlanBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly ||
		!result.Blocked || result.BlockReason != SelectionTrustedMaterializationPlanBlockadeReason ||
		selectionTrustedMaterializationPlanAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted materialization plan blockade identity or authority drifted")
	}
	return nil
}

func selectionTrustedMaterializationPlanAuthorityOpen(result SelectionTrustedMaterializationPlanBlockade) bool {
	return result.MaterializationPlanAuthorized || result.MaterializationPreflightDocumentIngestionAuthorized ||
		result.OperationDerivationAuthorized || result.CopyOperationPlanningAuthorized ||
		result.SourcePreflightRevalidationAuthorized || result.MaterializationPlanDocumentEmissionAuthorized ||
		result.LayoutPreflightAuthorized || result.LayoutResolutionDocumentIngestionAuthorized ||
		result.StagingRootTraversalAuthorized || result.SelectedSourceIdentityReadAuthorized ||
		result.StagedFileHashingAuthorized || result.MaterializationPreflightAuthorized ||
		result.StaticLayoutResolutionAuthorized || result.StaticLayoutManifestDocumentIngestionAuthorized ||
		result.ResolutionReviewDocumentIngestionAuthorized || result.PlacementResolutionAuthorized ||
		result.OverlapResolutionAuthorized || result.StaticLayoutManifestAuthorized || result.PayloadAdmissionDocumentIngestionAuthorized ||
		result.LayoutReviewDocumentIngestionAuthorized || result.TargetPathMappingAuthorized ||
		result.OverlapClassificationAuthorized || result.PayloadAdmissionAuthorized || result.DispositionDocumentIngestionAuthorized ||
		result.StaticLayoutEligibilityAuthorized || result.ReviewedNativePEAdmissionAuthorized ||
		result.ContentDispositionAuthorized || result.InventoryDocumentConsumptionAuthorized ||
		result.ReviewDocumentIngestionAuthorized || result.ManualReviewDispositionAuthorized ||
		result.StagedContentInventoryAuthorized || result.StagingTreeWalkAuthorized ||
		result.StagedFileInspectionAuthorized || result.ContentClassificationAuthorized ||
		result.FilesystemReadsAuthorized || result.FilesystemWritesAuthorized || result.ProviderCallsAuthorized ||
		result.DownloadAuthorized || result.ExecutionAuthorized || result.RuntimeActionAuthorized ||
		result.RuntimeCaptureAuthorized || result.RuntimeInputAuthorized || result.RuntimeLaunchAuthorized ||
		result.RuntimeOperationalExecutionAuthorized || result.GameOrMO2AccessAuthorized ||
		result.GameOrMO2ExecutionAuthorized || result.SKSELaunchAuthorized || result.FilesystemMutationAuthorized ||
		result.ConfigOrDriverWriteAuthorized || result.SaveOrCosaveWriteAuthorized || result.InstallationAuthorized ||
		result.ModActivationAuthorized || result.AutomaticModDeletionAuthorized || result.LOOTApplyAuthorized ||
		result.LoadOrderApplyAuthorized || result.FormalProfileWriteAuthorized || result.CapacityConsumptionAuthorized ||
		result.ProcessTerminationAuthorized || result.ShaderOrPostprocessInjectionAuthorized ||
		result.CloudAutomaticInvocationAuthorized || result.Event182Authorized || result.ProductionMergeAuthorized ||
		result.PublicReleaseAuthorized || result.SourcePromotionAuthorized
}

func selectionTrustedMaterializationPlanBlockadeIdentity(result SelectionTrustedMaterializationPlanBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
