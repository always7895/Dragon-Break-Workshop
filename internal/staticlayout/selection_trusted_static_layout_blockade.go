package staticlayout

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/payloadadmission"
)

const SelectionTrustedStaticLayoutBlockadeSchemaVersion = "modops.post-event181-static-layout-selection-trusted-payload-admission-blockade.v1"

const SelectionTrustedStaticLayoutBlockadeReason = "NO_EXPLICIT_FRESH_STATIC_LAYOUT_REVIEW_AUTHORITY"

type SelectionTrustedStaticLayoutBlockadeInputs struct {
	AdmissionBlockade       payloadadmission.SelectionTrustedPayloadAdmissionBlockade
	AdmissionBlockadeInputs payloadadmission.SelectionTrustedPayloadAdmissionBlockadeInputs
}

type SelectionTrustedStaticLayoutBlockade struct {
	SchemaVersion                               string `json:"schema_version"`
	PayloadAdmissionBlockadeBindingSHA256       string `json:"payload_admission_blockade_binding_sha256"`
	StagedContentInventoryBindingSHA256         string `json:"staged_content_inventory_blockade_binding_sha256"`
	StagingVerificationBindingSHA256            string `json:"staging_verification_blockade_binding_sha256"`
	QuarantineExtractionBindingSHA256           string `json:"quarantine_extraction_blockade_binding_sha256"`
	QuarantineVerificationBindingSHA256         string `json:"quarantine_verification_blockade_binding_sha256"`
	DownloadExecutionBlockadeBindingSHA256      string `json:"download_execution_blockade_binding_sha256"`
	SelectionTrustedPlanBindingSHA256           string `json:"selection_trusted_plan_binding_sha256"`
	AdaptiveTrustedPlanBindingSHA256            string `json:"adaptive_trusted_plan_binding_sha256"`
	SelectionTrustedManifestBindingSHA256       string `json:"selection_trusted_manifest_binding_sha256"`
	AdaptiveManifestBindingSHA256               string `json:"adaptive_manifest_binding_sha256"`
	FileSelectionEvidenceTrustBindingSHA256     string `json:"file_selection_evidence_trust_binding_sha256"`
	AcquisitionManifestDocumentSHA256           string `json:"acquisition_manifest_document_sha256"`
	LinkResolutionTrustBindingSHA256            string `json:"link_resolution_trust_binding_sha256"`
	LinkResolutionDocumentSHA256                string `json:"link_resolution_document_sha256"`
	DownloadPlanDocumentSHA256                  string `json:"download_plan_document_sha256"`
	DownloadPlanSHA256                          string `json:"download_plan_sha256"`
	ManifestEvaluationUnix                      int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                             bool   `json:"development_only"`
	PlanningOnly                                bool   `json:"planning_only"`
	ReadOnly                                    bool   `json:"read_only"`
	Blocked                                     bool   `json:"blocked"`
	BlockReason                                 string `json:"block_reason"`
	StaticLayoutManifestAuthorized              bool   `json:"static_layout_manifest_authorized"`
	PayloadAdmissionDocumentIngestionAuthorized bool   `json:"payload_admission_document_ingestion_authorized"`
	LayoutReviewDocumentIngestionAuthorized     bool   `json:"layout_review_document_ingestion_authorized"`
	TargetPathMappingAuthorized                 bool   `json:"target_path_mapping_authorized"`
	OverlapClassificationAuthorized             bool   `json:"overlap_classification_authorized"`
	PayloadAdmissionAuthorized                  bool   `json:"payload_admission_authorized"`
	DispositionDocumentIngestionAuthorized      bool   `json:"disposition_document_ingestion_authorized"`
	StaticLayoutEligibilityAuthorized           bool   `json:"static_layout_eligibility_authorized"`
	ReviewedNativePEAdmissionAuthorized         bool   `json:"reviewed_native_pe_admission_authorized"`
	ContentDispositionAuthorized                bool   `json:"content_disposition_authorized"`
	InventoryDocumentConsumptionAuthorized      bool   `json:"inventory_document_consumption_authorized"`
	ReviewDocumentIngestionAuthorized           bool   `json:"review_document_ingestion_authorized"`
	ManualReviewDispositionAuthorized           bool   `json:"manual_review_disposition_authorized"`
	StagedContentInventoryAuthorized            bool   `json:"staged_content_inventory_authorized"`
	StagingTreeWalkAuthorized                   bool   `json:"staging_tree_walk_authorized"`
	StagedFileInspectionAuthorized              bool   `json:"staged_file_inspection_authorized"`
	ContentClassificationAuthorized             bool   `json:"content_classification_authorized"`
	FilesystemReadsAuthorized                   bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                  bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                     bool   `json:"provider_calls_authorized"`
	DownloadAuthorized                          bool   `json:"download_authorized"`
	ExecutionAuthorized                         bool   `json:"execution_authorized"`
	RuntimeActionAuthorized                     bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                    bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                      bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                     bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized       bool   `json:"runtime_operational_execution_authorized"`
	GameOrMO2AccessAuthorized                   bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                        bool   `json:"skse_launch_authorized"`
	FilesystemMutationAuthorized                bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized               bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                 bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                      bool   `json:"installation_authorized"`
	ModActivationAuthorized                     bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized              bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                         bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                    bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                bool   `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized               bool   `json:"capacity_consumption_authorized"`
	ProcessTerminationAuthorized                bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized      bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized          bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                          bool   `json:"event182_authorized"`
	ProductionMergeAuthorized                   bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                     bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                   bool   `json:"source_promotion_authorized"`
	BindingSHA256                               string `json:"binding_sha256"`
}

func BuildSelectionTrustedStaticLayoutBlockade(inputs SelectionTrustedStaticLayoutBlockadeInputs) (SelectionTrustedStaticLayoutBlockade, error) {
	if err := payloadadmission.ValidateSelectionTrustedPayloadAdmissionBlockade(inputs.AdmissionBlockade, inputs.AdmissionBlockadeInputs); err != nil {
		return SelectionTrustedStaticLayoutBlockade{}, fmt.Errorf("selection-trusted payload admission blockade prerequisite: %w", err)
	}
	if !inputs.AdmissionBlockade.Blocked || inputs.AdmissionBlockade.BlockReason != payloadadmission.SelectionTrustedPayloadAdmissionBlockadeReason {
		return SelectionTrustedStaticLayoutBlockade{}, fmt.Errorf("selection-trusted payload admission blockade is not closed")
	}
	result := SelectionTrustedStaticLayoutBlockade{
		SchemaVersion:                           SelectionTrustedStaticLayoutBlockadeSchemaVersion,
		PayloadAdmissionBlockadeBindingSHA256:   inputs.AdmissionBlockade.BindingSHA256,
		StagedContentInventoryBindingSHA256:     inputs.AdmissionBlockade.StagedContentInventoryBindingSHA256,
		StagingVerificationBindingSHA256:        inputs.AdmissionBlockade.StagingVerificationBindingSHA256,
		QuarantineExtractionBindingSHA256:       inputs.AdmissionBlockade.QuarantineExtractionBindingSHA256,
		QuarantineVerificationBindingSHA256:     inputs.AdmissionBlockade.QuarantineVerificationBindingSHA256,
		DownloadExecutionBlockadeBindingSHA256:  inputs.AdmissionBlockade.DownloadExecutionBlockadeBindingSHA256,
		SelectionTrustedPlanBindingSHA256:       inputs.AdmissionBlockade.SelectionTrustedPlanBindingSHA256,
		AdaptiveTrustedPlanBindingSHA256:        inputs.AdmissionBlockade.AdaptiveTrustedPlanBindingSHA256,
		SelectionTrustedManifestBindingSHA256:   inputs.AdmissionBlockade.SelectionTrustedManifestBindingSHA256,
		AdaptiveManifestBindingSHA256:           inputs.AdmissionBlockade.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256: inputs.AdmissionBlockade.FileSelectionEvidenceTrustBindingSHA256,
		AcquisitionManifestDocumentSHA256:       inputs.AdmissionBlockade.AcquisitionManifestDocumentSHA256,
		LinkResolutionTrustBindingSHA256:        inputs.AdmissionBlockade.LinkResolutionTrustBindingSHA256,
		LinkResolutionDocumentSHA256:            inputs.AdmissionBlockade.LinkResolutionDocumentSHA256,
		DownloadPlanDocumentSHA256:              inputs.AdmissionBlockade.DownloadPlanDocumentSHA256,
		DownloadPlanSHA256:                      inputs.AdmissionBlockade.DownloadPlanSHA256,
		ManifestEvaluationUnix:                  inputs.AdmissionBlockade.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:            inputs.AdmissionBlockade.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                         true,
		PlanningOnly:                            true,
		ReadOnly:                                true,
		Blocked:                                 true,
		BlockReason:                             SelectionTrustedStaticLayoutBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedStaticLayoutBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedStaticLayoutBlockade(result SelectionTrustedStaticLayoutBlockade, inputs SelectionTrustedStaticLayoutBlockadeInputs) error {
	expected, err := BuildSelectionTrustedStaticLayoutBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.SchemaVersion != SelectionTrustedStaticLayoutBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != selectionTrustedStaticLayoutBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly ||
		!result.Blocked || result.BlockReason != SelectionTrustedStaticLayoutBlockadeReason ||
		selectionTrustedStaticLayoutAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted static layout blockade identity or authority drifted")
	}
	return nil
}

func selectionTrustedStaticLayoutAuthorityOpen(result SelectionTrustedStaticLayoutBlockade) bool {
	return result.StaticLayoutManifestAuthorized || result.PayloadAdmissionDocumentIngestionAuthorized ||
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

func selectionTrustedStaticLayoutBlockadeIdentity(result SelectionTrustedStaticLayoutBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
