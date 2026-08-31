package downloadplan

import (
	"encoding/json"
	"fmt"
	"reflect"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
)

const AdaptiveSelectionTrustedPlanSchemaVersion = "modops.post-event181-download-plan-selection-trusted-manifest-binding.v1"

type AdaptiveSelectionTrustedPlanInputs struct {
	Plan                           AdaptiveTrustedPlan
	PlanInputs                     AdaptiveTrustedPlanInputs
	SelectionTrustedManifest       acquisitionmanifest.AdaptiveSelectionTrustedManifest
	SelectionTrustedManifestInputs acquisitionmanifest.AdaptiveSelectionTrustedManifestInputs
}

type AdaptiveSelectionTrustedPlan struct {
	SchemaVersion                           string              `json:"schema_version"`
	AdaptiveTrustedPlanBindingSHA256        string              `json:"adaptive_trusted_plan_binding_sha256"`
	SelectionTrustedManifestBindingSHA256   string              `json:"selection_trusted_manifest_binding_sha256"`
	AdaptiveManifestBindingSHA256           string              `json:"adaptive_manifest_binding_sha256"`
	FileSelectionEvidenceTrustBindingSHA256 string              `json:"file_selection_evidence_trust_binding_sha256"`
	AcquisitionManifestDocumentSHA256       string              `json:"acquisition_manifest_document_sha256"`
	LinkResolutionTrustBindingSHA256        string              `json:"link_resolution_trust_binding_sha256"`
	DownloadPlanSHA256                      string              `json:"download_plan_sha256"`
	ManifestEvaluationUnix                  int64               `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix            int64               `json:"link_resolution_evaluation_unix"`
	Plan                                    AdaptiveTrustedPlan `json:"plan"`
	DevelopmentOnly                         bool                `json:"development_only"`
	PlanOnly                                bool                `json:"plan_only"`
	ReadOnly                                bool                `json:"read_only"`
	ProviderCallsAuthorized                 bool                `json:"provider_calls_authorized"`
	DownloadAuthorized                      bool                `json:"download_authorized"`
	ExecutionAuthorized                     bool                `json:"execution_authorized"`
	RuntimeActionAuthorized                 bool                `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                bool                `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                  bool                `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                 bool                `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized   bool                `json:"runtime_operational_execution_authorized"`
	GameOrMO2AccessAuthorized               bool                `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized            bool                `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                    bool                `json:"skse_launch_authorized"`
	FilesystemMutationAuthorized            bool                `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized           bool                `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized             bool                `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                  bool                `json:"installation_authorized"`
	ModActivationAuthorized                 bool                `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized          bool                `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                     bool                `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                bool                `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized            bool                `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized           bool                `json:"capacity_consumption_authorized"`
	ProcessTerminationAuthorized            bool                `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized  bool                `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized      bool                `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                      bool                `json:"event182_authorized"`
	ProductionMergeAuthorized               bool                `json:"production_merge_authorized"`
	PublicReleaseAuthorized                 bool                `json:"public_release_authorized"`
	SourcePromotionAuthorized               bool                `json:"source_promotion_authorized"`
	BindingSHA256                           string              `json:"binding_sha256"`
}

func BuildAdaptiveSelectionTrustedPlan(inputs AdaptiveSelectionTrustedPlanInputs) (AdaptiveSelectionTrustedPlan, error) {
	if err := ValidateAdaptiveTrustedPlan(inputs.Plan, inputs.PlanInputs); err != nil {
		return AdaptiveSelectionTrustedPlan{}, fmt.Errorf("adaptive trusted plan prerequisite: %w", err)
	}
	if err := acquisitionmanifest.ValidateAdaptiveSelectionTrustedManifest(
		inputs.SelectionTrustedManifest,
		inputs.SelectionTrustedManifestInputs,
	); err != nil {
		return AdaptiveSelectionTrustedPlan{}, fmt.Errorf("selection-trusted manifest prerequisite: %w", err)
	}
	if inputs.PlanInputs.ManifestEvaluationUnix <= 0 ||
		inputs.SelectionTrustedManifest.EvaluationUnix != inputs.PlanInputs.ManifestEvaluationUnix ||
		inputs.SelectionTrustedManifestInputs.EvaluationUnix != inputs.PlanInputs.ManifestEvaluationUnix ||
		!reflect.DeepEqual(inputs.SelectionTrustedManifest.Manifest, inputs.PlanInputs.AdaptiveManifest) ||
		inputs.SelectionTrustedManifest.AdaptiveManifestBindingSHA256 != inputs.Plan.AdaptiveManifestBindingSHA256 ||
		inputs.SelectionTrustedManifest.FileSelectionEvidenceTrustBindingSHA256 != inputs.PlanInputs.ManifestEvidenceTrust.BindingSHA256 ||
		inputs.SelectionTrustedManifest.ProposalDocumentSHA256 != inputs.PlanInputs.AdaptiveManifest.LegacyProposalDocumentSHA256 ||
		inputs.SelectionTrustedManifest.SelectionDocumentSHA256 != inputs.PlanInputs.AdaptiveManifest.SelectionDocumentSHA256 ||
		inputs.SelectionTrustedManifest.AcquisitionManifestSHA256 != inputs.PlanInputs.AdaptiveManifest.AcquisitionManifestSHA256 ||
		inputs.Plan.AcquisitionManifestDocumentSHA256 != adaptiveTrustedPlanBytesSHA256(inputs.PlanInputs.ManifestBytes) ||
		inputs.Plan.BindingSHA256 == "" ||
		inputs.SelectionTrustedManifest.BindingSHA256 == "" {
		return AdaptiveSelectionTrustedPlan{}, fmt.Errorf("selection-trusted manifest and download-plan identities drifted")
	}
	result := AdaptiveSelectionTrustedPlan{
		SchemaVersion:                           AdaptiveSelectionTrustedPlanSchemaVersion,
		AdaptiveTrustedPlanBindingSHA256:        inputs.Plan.BindingSHA256,
		SelectionTrustedManifestBindingSHA256:   inputs.SelectionTrustedManifest.BindingSHA256,
		AdaptiveManifestBindingSHA256:           inputs.SelectionTrustedManifest.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256: inputs.SelectionTrustedManifest.FileSelectionEvidenceTrustBindingSHA256,
		AcquisitionManifestDocumentSHA256:       inputs.Plan.AcquisitionManifestDocumentSHA256,
		LinkResolutionTrustBindingSHA256:        inputs.Plan.LinkResolutionTrustBindingSHA256,
		DownloadPlanSHA256:                      inputs.Plan.DownloadPlanSHA256,
		ManifestEvaluationUnix:                  inputs.Plan.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:            inputs.Plan.LinkResolutionEvaluationUnix,
		Plan:                                    inputs.Plan,
		DevelopmentOnly:                         true,
		PlanOnly:                                true,
		ReadOnly:                                true,
	}
	result.BindingSHA256 = adaptiveSelectionTrustedPlanIdentity(result)
	return result, nil
}

func ValidateAdaptiveSelectionTrustedPlan(result AdaptiveSelectionTrustedPlan, inputs AdaptiveSelectionTrustedPlanInputs) error {
	expected, err := BuildAdaptiveSelectionTrustedPlan(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != AdaptiveSelectionTrustedPlanSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != adaptiveSelectionTrustedPlanIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanOnly || !result.ReadOnly ||
		adaptiveSelectionTrustedPlanAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted download-plan identity or authority drifted")
	}
	return nil
}

func adaptiveSelectionTrustedPlanAuthorityOpen(result AdaptiveSelectionTrustedPlan) bool {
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

func adaptiveSelectionTrustedPlanIdentity(result AdaptiveSelectionTrustedPlan) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	return adaptiveTrustedPlanBytesSHA256(raw)
}
