package quarantinedownload

import (
	"bytes"
	"encoding/json"
	"fmt"
	"reflect"

	"skyrimmodops/supervisor/internal/downloadplan"
	"skyrimmodops/supervisor/internal/jsonx"
)

const AdaptiveSelectionTrustedExecutionBlockadeSchemaVersion = "modops.post-event181-quarantine-download-selection-trusted-execution-blockade.v1"

const AdaptiveSelectionTrustedExecutionBlockadeReason = AdaptiveExecutionBlockadeReason

type AdaptiveSelectionTrustedExecutionBlockadeInputs struct {
	TrustedPlan       downloadplan.AdaptiveSelectionTrustedPlan
	TrustedPlanInputs downloadplan.AdaptiveSelectionTrustedPlanInputs
	PlanBytes         []byte
}

type AdaptiveSelectionTrustedExecutionBlockade struct {
	SchemaVersion                           string `json:"schema_version"`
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

func BuildAdaptiveSelectionTrustedExecutionBlockade(inputs AdaptiveSelectionTrustedExecutionBlockadeInputs) (AdaptiveSelectionTrustedExecutionBlockade, error) {
	if err := downloadplan.ValidateAdaptiveSelectionTrustedPlan(inputs.TrustedPlan, inputs.TrustedPlanInputs); err != nil {
		return AdaptiveSelectionTrustedExecutionBlockade{}, fmt.Errorf("selection-trusted adaptive plan prerequisite: %w", err)
	}
	var plan downloadplan.Plan
	if err := jsonx.DecodeOneUnique(inputs.PlanBytes, &plan, true, true); err != nil {
		return AdaptiveSelectionTrustedExecutionBlockade{}, fmt.Errorf("download plan JSON ambiguity: %w", err)
	}
	expectedPlan := inputs.TrustedPlan.Plan.Plan
	if !reflect.DeepEqual(plan, expectedPlan) ||
		inputs.TrustedPlan.DownloadPlanSHA256 != adaptiveExecutionBlockadeValueSHA256(plan) {
		return AdaptiveSelectionTrustedExecutionBlockade{}, fmt.Errorf("download plan document or semantic identity drifted")
	}
	canonicalPlanBytes, err := json.Marshal(expectedPlan)
	if err != nil {
		return AdaptiveSelectionTrustedExecutionBlockade{}, fmt.Errorf("canonical download plan serialization: %w", err)
	}
	if !bytes.Equal(inputs.PlanBytes, canonicalPlanBytes) {
		return AdaptiveSelectionTrustedExecutionBlockade{}, fmt.Errorf("download plan serialized byte identity drifted")
	}
	if adaptiveExecutionPlanAuthorityOpen(plan) {
		return AdaptiveSelectionTrustedExecutionBlockade{}, fmt.Errorf("download plan authority boundary is open")
	}
	result := AdaptiveSelectionTrustedExecutionBlockade{
		SchemaVersion:                           AdaptiveSelectionTrustedExecutionBlockadeSchemaVersion,
		SelectionTrustedPlanBindingSHA256:       inputs.TrustedPlan.BindingSHA256,
		AdaptiveTrustedPlanBindingSHA256:        inputs.TrustedPlan.AdaptiveTrustedPlanBindingSHA256,
		SelectionTrustedManifestBindingSHA256:   inputs.TrustedPlan.SelectionTrustedManifestBindingSHA256,
		AdaptiveManifestBindingSHA256:           inputs.TrustedPlan.AdaptiveManifestBindingSHA256,
		FileSelectionEvidenceTrustBindingSHA256: inputs.TrustedPlan.FileSelectionEvidenceTrustBindingSHA256,
		AcquisitionManifestDocumentSHA256:       inputs.TrustedPlan.AcquisitionManifestDocumentSHA256,
		LinkResolutionTrustBindingSHA256:        inputs.TrustedPlan.LinkResolutionTrustBindingSHA256,
		LinkResolutionDocumentSHA256:            inputs.TrustedPlan.Plan.LinkResolutionDocumentSHA256,
		DownloadPlanDocumentSHA256:              sha256Upper(inputs.PlanBytes),
		DownloadPlanSHA256:                      inputs.TrustedPlan.DownloadPlanSHA256,
		ManifestEvaluationUnix:                  inputs.TrustedPlan.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:            inputs.TrustedPlan.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                         true,
		PlanningOnly:                            true,
		ReadOnly:                                true,
		Blocked:                                 true,
		BlockReason:                             AdaptiveSelectionTrustedExecutionBlockadeReason,
	}
	result.BindingSHA256 = adaptiveSelectionTrustedExecutionBlockadeIdentity(result)
	return result, nil
}

func ValidateAdaptiveSelectionTrustedExecutionBlockade(result AdaptiveSelectionTrustedExecutionBlockade, inputs AdaptiveSelectionTrustedExecutionBlockadeInputs) error {
	expected, err := BuildAdaptiveSelectionTrustedExecutionBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != AdaptiveSelectionTrustedExecutionBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != adaptiveSelectionTrustedExecutionBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly ||
		!result.Blocked || result.BlockReason != AdaptiveSelectionTrustedExecutionBlockadeReason ||
		adaptiveSelectionTrustedExecutionAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted quarantine execution blockade identity or authority drifted")
	}
	return nil
}

func adaptiveSelectionTrustedExecutionAuthorityOpen(result AdaptiveSelectionTrustedExecutionBlockade) bool {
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

func adaptiveSelectionTrustedExecutionBlockadeIdentity(result AdaptiveSelectionTrustedExecutionBlockade) string {
	result.BindingSHA256 = ""
	return adaptiveExecutionBlockadeValueSHA256(result)
}
