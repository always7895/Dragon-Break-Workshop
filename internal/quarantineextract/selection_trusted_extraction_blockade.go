package quarantineextract

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/quarantineverify"
)

const SelectionTrustedExtractionBlockadeSchemaVersion = "modops.post-event181-quarantine-extraction-selection-trusted-blockade.v1"

const SelectionTrustedExtractionBlockadeReason = "NO_EXPLICIT_FRESH_QUARANTINE_EXTRACTION_AUTHORITY"

type SelectionTrustedExtractionBlockadeInputs struct {
	VerificationBlockade       quarantineverify.SelectionTrustedVerificationBlockade
	VerificationBlockadeInputs quarantineverify.SelectionTrustedVerificationBlockadeInputs
}

type SelectionTrustedExtractionBlockade struct {
	SchemaVersion                           string `json:"schema_version"`
	QuarantineVerificationBindingSHA256     string `json:"quarantine_verification_blockade_binding_sha256"`
	DownloadExecutionBlockadeBindingSHA256  string `json:"download_execution_blockade_binding_sha256"`
	SelectionTrustedPlanBindingSHA256       string `json:"selection_trusted_plan_binding_sha256"`
	AdaptiveTrustedPlanBindingSHA256        string `json:"adaptive_trusted_plan_binding_sha256"`
	SelectionTrustedManifestBindingSHA256   string `json:"selection_trusted_manifest_binding_sha256"`
	AdaptiveManifestBindingSHA256           string `json:"adaptive_manifest_binding_sha256"`
	FileSelectionEvidenceTrustBindingSHA256 string `json:"file_selection_evidence_trust_binding_sha256"`
	AcquisitionManifestDocumentSHA256       string `json:"acquisition_manifest_document_sha256"`
	LinkResolutionTrustBindingSHA256        string `json:"link_resolution_trust_binding_sha256"`
	LinkResolutionDocumentSHA256            string `json:"link_resolution_document_sha256"`
	DownloadPlanDocumentSHA256              string `json:"download_plan_document_sha256"`
	DownloadPlanSHA256                      string `json:"download_plan_sha256"`
	ManifestEvaluationUnix                  int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix            int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                         bool   `json:"development_only"`
	PlanningOnly                            bool   `json:"planning_only"`
	ReadOnly                                bool   `json:"read_only"`
	Blocked                                 bool   `json:"blocked"`
	BlockReason                             string `json:"block_reason"`
	ArchiveExtractionAuthorized             bool   `json:"archive_extraction_authorized"`
	StagingRootCreationAuthorized           bool   `json:"staging_root_creation_authorized"`
	FilesystemReadsAuthorized               bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized              bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                 bool   `json:"provider_calls_authorized"`
	DownloadAuthorized                      bool   `json:"download_authorized"`
	ExecutionAuthorized                     bool   `json:"execution_authorized"`
	RuntimeActionAuthorized                 bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                  bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                 bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized   bool   `json:"runtime_operational_execution_authorized"`
	GameOrMO2AccessAuthorized               bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized            bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                    bool   `json:"skse_launch_authorized"`
	FilesystemMutationAuthorized            bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized           bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized             bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                  bool   `json:"installation_authorized"`
	ModActivationAuthorized                 bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized          bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                     bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized            bool   `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized           bool   `json:"capacity_consumption_authorized"`
	ProcessTerminationAuthorized            bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized  bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized      bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                      bool   `json:"event182_authorized"`
	ProductionMergeAuthorized               bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                 bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized               bool   `json:"source_promotion_authorized"`
	BindingSHA256                           string `json:"binding_sha256"`
}

func BuildSelectionTrustedExtractionBlockade(inputs SelectionTrustedExtractionBlockadeInputs) (SelectionTrustedExtractionBlockade, error) {
	if err := quarantineverify.ValidateSelectionTrustedVerificationBlockade(inputs.VerificationBlockade, inputs.VerificationBlockadeInputs); err != nil {
		return SelectionTrustedExtractionBlockade{}, fmt.Errorf("selection-trusted quarantine verification blockade prerequisite: %w", err)
	}
	if !inputs.VerificationBlockade.Blocked || inputs.VerificationBlockade.BlockReason != quarantineverify.SelectionTrustedVerificationBlockadeReason {
		return SelectionTrustedExtractionBlockade{}, fmt.Errorf("selection-trusted quarantine verification blockade is not closed")
	}
	result := SelectionTrustedExtractionBlockade{
		SchemaVersion:                           SelectionTrustedExtractionBlockadeSchemaVersion,
		QuarantineVerificationBindingSHA256:     inputs.VerificationBlockade.BindingSHA256,
		DownloadExecutionBlockadeBindingSHA256:  inputs.VerificationBlockade.DownloadExecutionBlockadeBindingSHA256,
		SelectionTrustedPlanBindingSHA256:       inputs.VerificationBlockade.SelectionTrustedPlanBindingSHA256,
		AdaptiveTrustedPlanBindingSHA256:        inputs.VerificationBlockade.AdaptiveTrustedPlanBindingSHA256,
		SelectionTrustedManifestBindingSHA256:   inputs.VerificationBlockade.SelectionTrustedManifestBindingSHA256,
		AdaptiveManifestBindingSHA256:           inputs.VerificationBlockade.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256: inputs.VerificationBlockade.FileSelectionEvidenceTrustBindingSHA256,
		AcquisitionManifestDocumentSHA256:       inputs.VerificationBlockade.AcquisitionManifestDocumentSHA256,
		LinkResolutionTrustBindingSHA256:        inputs.VerificationBlockade.LinkResolutionTrustBindingSHA256,
		LinkResolutionDocumentSHA256:            inputs.VerificationBlockade.LinkResolutionDocumentSHA256,
		DownloadPlanDocumentSHA256:              inputs.VerificationBlockade.DownloadPlanDocumentSHA256,
		DownloadPlanSHA256:                      inputs.VerificationBlockade.DownloadPlanSHA256,
		ManifestEvaluationUnix:                  inputs.VerificationBlockade.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:            inputs.VerificationBlockade.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                         true,
		PlanningOnly:                            true,
		ReadOnly:                                true,
		Blocked:                                 true,
		BlockReason:                             SelectionTrustedExtractionBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedExtractionBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedExtractionBlockade(result SelectionTrustedExtractionBlockade, inputs SelectionTrustedExtractionBlockadeInputs) error {
	expected, err := BuildSelectionTrustedExtractionBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.SchemaVersion != SelectionTrustedExtractionBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != selectionTrustedExtractionBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly ||
		!result.Blocked || result.BlockReason != SelectionTrustedExtractionBlockadeReason ||
		selectionTrustedExtractionAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted quarantine extraction blockade identity or authority drifted")
	}
	return nil
}

func selectionTrustedExtractionAuthorityOpen(result SelectionTrustedExtractionBlockade) bool {
	return result.ArchiveExtractionAuthorized || result.StagingRootCreationAuthorized ||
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

func selectionTrustedExtractionBlockadeIdentity(result SelectionTrustedExtractionBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
