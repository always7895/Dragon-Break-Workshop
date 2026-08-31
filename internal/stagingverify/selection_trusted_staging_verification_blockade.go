package stagingverify

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/quarantineextract"
)

const SelectionTrustedStagingVerificationBlockadeSchemaVersion = "modops.post-event181-staging-verification-selection-trusted-blockade.v1"

const SelectionTrustedStagingVerificationBlockadeReason = "NO_EXPLICIT_FRESH_STAGING_VERIFICATION_AUTHORITY"

type SelectionTrustedStagingVerificationBlockadeInputs struct {
	ExtractionBlockade       quarantineextract.SelectionTrustedExtractionBlockade
	ExtractionBlockadeInputs quarantineextract.SelectionTrustedExtractionBlockadeInputs
}

type SelectionTrustedStagingVerificationBlockade struct {
	SchemaVersion                           string `json:"schema_version"`
	QuarantineExtractionBindingSHA256       string `json:"quarantine_extraction_blockade_binding_sha256"`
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
	StagingVerificationAuthorized           bool   `json:"staging_verification_authorized"`
	StagingTreeWalkAuthorized               bool   `json:"staging_tree_walk_authorized"`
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

func BuildSelectionTrustedStagingVerificationBlockade(inputs SelectionTrustedStagingVerificationBlockadeInputs) (SelectionTrustedStagingVerificationBlockade, error) {
	if err := quarantineextract.ValidateSelectionTrustedExtractionBlockade(inputs.ExtractionBlockade, inputs.ExtractionBlockadeInputs); err != nil {
		return SelectionTrustedStagingVerificationBlockade{}, fmt.Errorf("selection-trusted quarantine extraction blockade prerequisite: %w", err)
	}
	if !inputs.ExtractionBlockade.Blocked || inputs.ExtractionBlockade.BlockReason != quarantineextract.SelectionTrustedExtractionBlockadeReason {
		return SelectionTrustedStagingVerificationBlockade{}, fmt.Errorf("selection-trusted quarantine extraction blockade is not closed")
	}
	result := SelectionTrustedStagingVerificationBlockade{
		SchemaVersion:                           SelectionTrustedStagingVerificationBlockadeSchemaVersion,
		QuarantineExtractionBindingSHA256:       inputs.ExtractionBlockade.BindingSHA256,
		QuarantineVerificationBindingSHA256:     inputs.ExtractionBlockade.QuarantineVerificationBindingSHA256,
		DownloadExecutionBlockadeBindingSHA256:  inputs.ExtractionBlockade.DownloadExecutionBlockadeBindingSHA256,
		SelectionTrustedPlanBindingSHA256:       inputs.ExtractionBlockade.SelectionTrustedPlanBindingSHA256,
		AdaptiveTrustedPlanBindingSHA256:        inputs.ExtractionBlockade.AdaptiveTrustedPlanBindingSHA256,
		SelectionTrustedManifestBindingSHA256:   inputs.ExtractionBlockade.SelectionTrustedManifestBindingSHA256,
		AdaptiveManifestBindingSHA256:           inputs.ExtractionBlockade.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256: inputs.ExtractionBlockade.FileSelectionEvidenceTrustBindingSHA256,
		AcquisitionManifestDocumentSHA256:       inputs.ExtractionBlockade.AcquisitionManifestDocumentSHA256,
		LinkResolutionTrustBindingSHA256:        inputs.ExtractionBlockade.LinkResolutionTrustBindingSHA256,
		LinkResolutionDocumentSHA256:            inputs.ExtractionBlockade.LinkResolutionDocumentSHA256,
		DownloadPlanDocumentSHA256:              inputs.ExtractionBlockade.DownloadPlanDocumentSHA256,
		DownloadPlanSHA256:                      inputs.ExtractionBlockade.DownloadPlanSHA256,
		ManifestEvaluationUnix:                  inputs.ExtractionBlockade.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:            inputs.ExtractionBlockade.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                         true,
		PlanningOnly:                            true,
		ReadOnly:                                true,
		Blocked:                                 true,
		BlockReason:                             SelectionTrustedStagingVerificationBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedStagingVerificationBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedStagingVerificationBlockade(result SelectionTrustedStagingVerificationBlockade, inputs SelectionTrustedStagingVerificationBlockadeInputs) error {
	expected, err := BuildSelectionTrustedStagingVerificationBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.SchemaVersion != SelectionTrustedStagingVerificationBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != selectionTrustedStagingVerificationBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly ||
		!result.Blocked || result.BlockReason != SelectionTrustedStagingVerificationBlockadeReason ||
		selectionTrustedStagingVerificationAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted staging verification blockade identity or authority drifted")
	}
	return nil
}

func selectionTrustedStagingVerificationAuthorityOpen(result SelectionTrustedStagingVerificationBlockade) bool {
	return result.StagingVerificationAuthorized || result.StagingTreeWalkAuthorized ||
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

func selectionTrustedStagingVerificationBlockadeIdentity(result SelectionTrustedStagingVerificationBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
