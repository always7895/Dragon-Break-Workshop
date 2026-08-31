package acquisitionmanifest

import (
	"encoding/json"
	"fmt"
	"reflect"

	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/proposalpipeline"
)

const AdaptiveSelectionTrustedManifestSchemaVersion = "modops.post-event181-acquisition-manifest-file-selection-trust-binding.v1"

type AdaptiveSelectionTrustedManifestInputs struct {
	Manifest                   AdaptiveTrustedManifest
	Admission                  proposalpipeline.AdaptiveTrustedAdmission
	Envelope                   modlistplanner.AdaptiveTrustedProposalEnvelope
	AdaptiveEvidenceTrust      modlistplanner.AdaptiveAdmissionEvidenceTrustBinding
	HardwareProfile            hardwareprofile.Profile
	Catalog                    modlistplanner.Catalog
	AdaptiveRequest            modlistplanner.AdaptiveRequest
	AdaptiveEvidence           []modlistplanner.AdaptiveEvidence
	AdaptiveProposal           modlistplanner.AdaptiveProposal
	FileSelectionEvidenceTrust AcquisitionFileSelectionEvidenceTrustBinding
	EvaluationUnix             int64
	ProposalBytes              []byte
	SelectionBytes             []byte
}

type AdaptiveSelectionTrustedManifest struct {
	SchemaVersion                           string                  `json:"schema_version"`
	AdaptiveManifestBindingSHA256           string                  `json:"adaptive_manifest_binding_sha256"`
	FileSelectionEvidenceTrustBindingSHA256 string                  `json:"file_selection_evidence_trust_binding_sha256"`
	ProposalDocumentSHA256                  string                  `json:"proposal_document_sha256"`
	SelectionDocumentSHA256                 string                  `json:"selection_document_sha256"`
	AcquisitionManifestSHA256               string                  `json:"acquisition_manifest_sha256"`
	EvaluationUnix                          int64                   `json:"evaluation_unix"`
	Manifest                                AdaptiveTrustedManifest `json:"manifest"`
	DevelopmentOnly                         bool                    `json:"development_only"`
	ProposalOnly                            bool                    `json:"proposal_only"`
	ReadOnly                                bool                    `json:"read_only"`
	ProviderCallsAuthorized                 bool                    `json:"provider_calls_authorized"`
	DownloadAuthorized                      bool                    `json:"download_authorized"`
	ExecutionAuthorized                     bool                    `json:"execution_authorized"`
	RuntimeActionAuthorized                 bool                    `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                bool                    `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                  bool                    `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                 bool                    `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized   bool                    `json:"runtime_operational_execution_authorized"`
	GameOrMO2AccessAuthorized               bool                    `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized            bool                    `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                    bool                    `json:"skse_launch_authorized"`
	FilesystemMutationAuthorized            bool                    `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized           bool                    `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized             bool                    `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                  bool                    `json:"installation_authorized"`
	ModActivationAuthorized                 bool                    `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized          bool                    `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                     bool                    `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                bool                    `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized            bool                    `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized           bool                    `json:"capacity_consumption_authorized"`
	ProcessTerminationAuthorized            bool                    `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized  bool                    `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized      bool                    `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                      bool                    `json:"event182_authorized"`
	ProductionMergeAuthorized               bool                    `json:"production_merge_authorized"`
	PublicReleaseAuthorized                 bool                    `json:"public_release_authorized"`
	SourcePromotionAuthorized               bool                    `json:"source_promotion_authorized"`
	BindingSHA256                           string                  `json:"binding_sha256"`
}

func BuildAdaptiveSelectionTrustedManifest(inputs AdaptiveSelectionTrustedManifestInputs) (AdaptiveSelectionTrustedManifest, error) {
	if inputs.EvaluationUnix <= 0 {
		return AdaptiveSelectionTrustedManifest{}, fmt.Errorf("adaptive manifest evaluation_unix must be positive")
	}
	if err := ValidateAdaptiveTrustedManifest(
		inputs.Manifest,
		inputs.Admission,
		inputs.Envelope,
		inputs.AdaptiveEvidenceTrust,
		inputs.HardwareProfile,
		inputs.Catalog,
		inputs.AdaptiveRequest,
		inputs.AdaptiveEvidence,
		inputs.AdaptiveProposal,
		inputs.EvaluationUnix,
		inputs.ProposalBytes,
		inputs.SelectionBytes,
	); err != nil {
		return AdaptiveSelectionTrustedManifest{}, fmt.Errorf("adaptive trusted manifest prerequisite: %w", err)
	}
	if err := ValidateAcquisitionFileSelectionEvidenceTrustBinding(
		inputs.FileSelectionEvidenceTrust,
		inputs.ProposalBytes,
		inputs.SelectionBytes,
		inputs.Manifest.Manifest,
		inputs.EvaluationUnix,
	); err != nil {
		return AdaptiveSelectionTrustedManifest{}, fmt.Errorf("file-selection evidence trust prerequisite: %w", err)
	}
	if inputs.FileSelectionEvidenceTrust.EvaluationUnix != inputs.EvaluationUnix ||
		inputs.FileSelectionEvidenceTrust.ProposalDocumentSHA256 != inputs.Manifest.LegacyProposalDocumentSHA256 ||
		inputs.FileSelectionEvidenceTrust.SelectionDocumentSHA256 != inputs.Manifest.SelectionDocumentSHA256 ||
		inputs.FileSelectionEvidenceTrust.AcquisitionManifestSHA256 != inputs.Manifest.AcquisitionManifestSHA256 ||
		inputs.FileSelectionEvidenceTrust.BindingSHA256 == "" {
		return AdaptiveSelectionTrustedManifest{}, fmt.Errorf("file-selection evidence trust identity or evaluation drifted")
	}
	result := AdaptiveSelectionTrustedManifest{
		SchemaVersion:                           AdaptiveSelectionTrustedManifestSchemaVersion,
		AdaptiveManifestBindingSHA256:           inputs.Manifest.BindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256: inputs.FileSelectionEvidenceTrust.BindingSHA256,
		ProposalDocumentSHA256:                  inputs.FileSelectionEvidenceTrust.ProposalDocumentSHA256,
		SelectionDocumentSHA256:                 inputs.FileSelectionEvidenceTrust.SelectionDocumentSHA256,
		AcquisitionManifestSHA256:               inputs.FileSelectionEvidenceTrust.AcquisitionManifestSHA256,
		EvaluationUnix:                          inputs.EvaluationUnix,
		Manifest:                                inputs.Manifest,
		DevelopmentOnly:                         true,
		ProposalOnly:                            true,
		ReadOnly:                                true,
	}
	result.BindingSHA256 = adaptiveSelectionTrustedManifestIdentity(result)
	return result, nil
}

func ValidateAdaptiveSelectionTrustedManifest(result AdaptiveSelectionTrustedManifest, inputs AdaptiveSelectionTrustedManifestInputs) error {
	expected, err := BuildAdaptiveSelectionTrustedManifest(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != AdaptiveSelectionTrustedManifestSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != adaptiveSelectionTrustedManifestIdentity(result) ||
		!result.DevelopmentOnly || !result.ProposalOnly || !result.ReadOnly ||
		adaptiveSelectionTrustedManifestAuthorityOpen(result) {
		return fmt.Errorf("adaptive selection-trusted manifest identity or authority drifted")
	}
	return nil
}

func adaptiveSelectionTrustedManifestAuthorityOpen(result AdaptiveSelectionTrustedManifest) bool {
	return result.ProviderCallsAuthorized || result.DownloadAuthorized || result.ExecutionAuthorized ||
		result.RuntimeActionAuthorized || result.RuntimeCaptureAuthorized || result.RuntimeInputAuthorized ||
		result.RuntimeLaunchAuthorized || result.RuntimeOperationalExecutionAuthorized ||
		result.GameOrMO2AccessAuthorized || result.GameOrMO2ExecutionAuthorized || result.SKSELaunchAuthorized ||
		result.FilesystemMutationAuthorized || result.ConfigOrDriverWriteAuthorized || result.SaveOrCosaveWriteAuthorized ||
		result.InstallationAuthorized || result.ModActivationAuthorized || result.AutomaticModDeletionAuthorized ||
		result.LOOTApplyAuthorized || result.LoadOrderApplyAuthorized || result.FormalProfileWriteAuthorized ||
		result.CapacityConsumptionAuthorized || result.ProcessTerminationAuthorized ||
		result.ShaderOrPostprocessInjectionAuthorized || result.CloudAutomaticInvocationAuthorized ||
		result.Event182Authorized || result.ProductionMergeAuthorized || result.PublicReleaseAuthorized ||
		result.SourcePromotionAuthorized
}

func adaptiveSelectionTrustedManifestIdentity(result AdaptiveSelectionTrustedManifest) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	return sha256Upper(raw)
}
