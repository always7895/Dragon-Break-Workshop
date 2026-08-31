package quarantineverify

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/quarantinedownload"
)

const SelectionTrustedVerificationBlockadeSchemaVersion = "modops.post-event181-quarantine-verification-selection-trusted-blockade.v1"

const SelectionTrustedVerificationBlockadeReason = "NO_EXPLICIT_FRESH_QUARANTINE_ARCHIVE_VERIFICATION_AUTHORITY"

type SelectionTrustedVerificationBlockadeInputs struct {
	DownloadBlockade       quarantinedownload.AdaptiveSelectionTrustedExecutionBlockade
	DownloadBlockadeInputs quarantinedownload.AdaptiveSelectionTrustedExecutionBlockadeInputs
}

type SelectionTrustedVerificationBlockade struct {
	SchemaVersion                           string `json:"schema_version"`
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
	ArchiveVerificationAuthorized           bool   `json:"archive_verification_authorized"`
	FilesystemReadsAuthorized               bool   `json:"filesystem_reads_authorized"`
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

func BuildSelectionTrustedVerificationBlockade(inputs SelectionTrustedVerificationBlockadeInputs) (SelectionTrustedVerificationBlockade, error) {
	if err := quarantinedownload.ValidateAdaptiveSelectionTrustedExecutionBlockade(inputs.DownloadBlockade, inputs.DownloadBlockadeInputs); err != nil {
		return SelectionTrustedVerificationBlockade{}, fmt.Errorf("selection-trusted download blockade prerequisite: %w", err)
	}
	if !inputs.DownloadBlockade.Blocked || inputs.DownloadBlockade.BlockReason != quarantinedownload.AdaptiveSelectionTrustedExecutionBlockadeReason {
		return SelectionTrustedVerificationBlockade{}, fmt.Errorf("selection-trusted download blockade is not closed")
	}
	result := SelectionTrustedVerificationBlockade{
		SchemaVersion:                           SelectionTrustedVerificationBlockadeSchemaVersion,
		DownloadExecutionBlockadeBindingSHA256:  inputs.DownloadBlockade.BindingSHA256,
		SelectionTrustedPlanBindingSHA256:       inputs.DownloadBlockade.SelectionTrustedPlanBindingSHA256,
		AdaptiveTrustedPlanBindingSHA256:        inputs.DownloadBlockade.AdaptiveTrustedPlanBindingSHA256,
		SelectionTrustedManifestBindingSHA256:   inputs.DownloadBlockade.SelectionTrustedManifestBindingSHA256,
		AdaptiveManifestBindingSHA256:           inputs.DownloadBlockade.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256: inputs.DownloadBlockade.FileSelectionEvidenceTrustBindingSHA256,
		AcquisitionManifestDocumentSHA256:       inputs.DownloadBlockade.AcquisitionManifestDocumentSHA256,
		LinkResolutionTrustBindingSHA256:        inputs.DownloadBlockade.LinkResolutionTrustBindingSHA256,
		LinkResolutionDocumentSHA256:            inputs.DownloadBlockade.LinkResolutionDocumentSHA256,
		DownloadPlanDocumentSHA256:              inputs.DownloadBlockade.DownloadPlanDocumentSHA256,
		DownloadPlanSHA256:                      inputs.DownloadBlockade.DownloadPlanSHA256,
		ManifestEvaluationUnix:                  inputs.DownloadBlockade.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:            inputs.DownloadBlockade.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                         true,
		PlanningOnly:                            true,
		ReadOnly:                                true,
		Blocked:                                 true,
		BlockReason:                             SelectionTrustedVerificationBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedVerificationBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedVerificationBlockade(result SelectionTrustedVerificationBlockade, inputs SelectionTrustedVerificationBlockadeInputs) error {
	expected, err := BuildSelectionTrustedVerificationBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.SchemaVersion != SelectionTrustedVerificationBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != selectionTrustedVerificationBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly ||
		!result.Blocked || result.BlockReason != SelectionTrustedVerificationBlockadeReason ||
		selectionTrustedVerificationAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted quarantine verification blockade identity or authority drifted")
	}
	return nil
}

func selectionTrustedVerificationAuthorityOpen(result SelectionTrustedVerificationBlockade) bool {
	return result.ArchiveVerificationAuthorized || result.FilesystemReadsAuthorized || result.ProviderCallsAuthorized ||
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

func selectionTrustedVerificationBlockadeIdentity(result SelectionTrustedVerificationBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
