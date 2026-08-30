package quarantinedownload

import (
	"bytes"
	"encoding/json"
	"fmt"
	"reflect"

	"skyrimmodops/supervisor/internal/downloadplan"
	"skyrimmodops/supervisor/internal/jsonx"
)

const AdaptiveExecutionBlockadeSchemaVersion = "modops.post-event181-quarantine-download-execution-blockade.v1"

const AdaptiveExecutionBlockadeReason = "NO_EXPLICIT_FRESH_OPERATIONAL_DOWNLOAD_AUTHORITY"

type AdaptiveExecutionBlockadeInputs struct {
	TrustedPlan       downloadplan.AdaptiveTrustedPlan
	TrustedPlanInputs downloadplan.AdaptiveTrustedPlanInputs
	PlanBytes         []byte
}

type AdaptiveExecutionBlockade struct {
	SchemaVersion                          string `json:"schema_version"`
	TrustedPlanBindingSHA256               string `json:"trusted_plan_binding_sha256"`
	AdaptiveManifestBindingSHA256          string `json:"adaptive_manifest_binding_sha256"`
	AcquisitionManifestDocumentSHA256      string `json:"acquisition_manifest_document_sha256"`
	LinkResolutionTrustBindingSHA256       string `json:"link_resolution_trust_binding_sha256"`
	LinkResolutionDocumentSHA256           string `json:"link_resolution_document_sha256"`
	DownloadPlanDocumentSHA256             string `json:"download_plan_document_sha256"`
	DownloadPlanSHA256                     string `json:"download_plan_sha256"`
	ManifestEvaluationUnix                 int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix           int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                        bool   `json:"development_only"`
	PlanningOnly                           bool   `json:"planning_only"`
	ReadOnly                               bool   `json:"read_only"`
	Blocked                                bool   `json:"blocked"`
	BlockReason                            string `json:"block_reason"`
	ProviderCallsAuthorized                bool   `json:"provider_calls_authorized"`
	DownloadAuthorized                     bool   `json:"download_authorized"`
	ExecutionAuthorized                    bool   `json:"execution_authorized"`
	RuntimeActionAuthorized                bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized               bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                 bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized  bool   `json:"runtime_operational_execution_authorized"`
	GameOrMO2AccessAuthorized              bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized           bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                   bool   `json:"skse_launch_authorized"`
	FilesystemMutationAuthorized           bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized          bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized            bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                 bool   `json:"installation_authorized"`
	ModActivationAuthorized                bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized         bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                    bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized           bool   `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized          bool   `json:"capacity_consumption_authorized"`
	ProcessTerminationAuthorized           bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized     bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                     bool   `json:"event182_authorized"`
	ProductionMergeAuthorized              bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized              bool   `json:"source_promotion_authorized"`
	BindingSHA256                          string `json:"binding_sha256"`
}

func BuildAdaptiveExecutionBlockade(inputs AdaptiveExecutionBlockadeInputs) (AdaptiveExecutionBlockade, error) {
	if err := downloadplan.ValidateAdaptiveTrustedPlan(inputs.TrustedPlan, inputs.TrustedPlanInputs); err != nil {
		return AdaptiveExecutionBlockade{}, fmt.Errorf("adaptive trusted plan prerequisite: %w", err)
	}
	var plan downloadplan.Plan
	if err := jsonx.DecodeOneUnique(inputs.PlanBytes, &plan, true, true); err != nil {
		return AdaptiveExecutionBlockade{}, fmt.Errorf("download plan JSON ambiguity: %w", err)
	}
	if !reflect.DeepEqual(plan, inputs.TrustedPlan.Plan) ||
		inputs.TrustedPlan.DownloadPlanSHA256 != adaptiveExecutionBlockadeValueSHA256(plan) {
		return AdaptiveExecutionBlockade{}, fmt.Errorf("download plan document or semantic identity drifted")
	}
	canonicalPlanBytes, err := json.Marshal(inputs.TrustedPlan.Plan)
	if err != nil {
		return AdaptiveExecutionBlockade{}, fmt.Errorf("canonical download plan serialization: %w", err)
	}
	if !bytes.Equal(inputs.PlanBytes, canonicalPlanBytes) {
		return AdaptiveExecutionBlockade{}, fmt.Errorf("download plan serialized byte identity drifted")
	}
	if adaptiveExecutionPlanAuthorityOpen(plan) {
		return AdaptiveExecutionBlockade{}, fmt.Errorf("download plan authority boundary is open")
	}
	result := AdaptiveExecutionBlockade{
		SchemaVersion:                     AdaptiveExecutionBlockadeSchemaVersion,
		TrustedPlanBindingSHA256:          inputs.TrustedPlan.BindingSHA256,
		AdaptiveManifestBindingSHA256:     inputs.TrustedPlan.AdaptiveManifestBindingSHA256,
		AcquisitionManifestDocumentSHA256: inputs.TrustedPlan.AcquisitionManifestDocumentSHA256,
		LinkResolutionTrustBindingSHA256:  inputs.TrustedPlan.LinkResolutionTrustBindingSHA256,
		LinkResolutionDocumentSHA256:      inputs.TrustedPlan.LinkResolutionDocumentSHA256,
		DownloadPlanDocumentSHA256:        sha256Upper(inputs.PlanBytes),
		DownloadPlanSHA256:                inputs.TrustedPlan.DownloadPlanSHA256,
		ManifestEvaluationUnix:            inputs.TrustedPlan.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:      inputs.TrustedPlan.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                   true,
		PlanningOnly:                      true,
		ReadOnly:                          true,
		Blocked:                           true,
		BlockReason:                       AdaptiveExecutionBlockadeReason,
	}
	result.BindingSHA256 = adaptiveExecutionBlockadeIdentity(result)
	return result, nil
}

func ValidateAdaptiveExecutionBlockade(result AdaptiveExecutionBlockade, inputs AdaptiveExecutionBlockadeInputs) error {
	expected, err := BuildAdaptiveExecutionBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.BindingSHA256 == "" ||
		result.BindingSHA256 != adaptiveExecutionBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly ||
		!result.Blocked || result.BlockReason != AdaptiveExecutionBlockadeReason ||
		adaptiveExecutionAuthorityOpen(result) {
		return fmt.Errorf("adaptive quarantine execution blockade identity or authority drifted")
	}
	return nil
}

func adaptiveExecutionPlanAuthorityOpen(plan downloadplan.Plan) bool {
	return !plan.PlanOnly || plan.ProviderCallsMade || plan.RawDownloadURLsPresent ||
		plan.FilesystemWritesAuthorized || plan.DownloadAuthorized ||
		plan.FormalProfileWrite || plan.ModActivation || plan.LOOTApply ||
		plan.LoadOrderApply || plan.CloudAutomaticInvocation
}

func adaptiveExecutionAuthorityOpen(result AdaptiveExecutionBlockade) bool {
	return result.ProviderCallsAuthorized || result.DownloadAuthorized || result.ExecutionAuthorized ||
		result.RuntimeActionAuthorized || result.RuntimeCaptureAuthorized ||
		result.RuntimeInputAuthorized || result.RuntimeLaunchAuthorized ||
		result.RuntimeOperationalExecutionAuthorized || result.GameOrMO2AccessAuthorized ||
		result.GameOrMO2ExecutionAuthorized || result.SKSELaunchAuthorized ||
		result.FilesystemMutationAuthorized || result.ConfigOrDriverWriteAuthorized ||
		result.SaveOrCosaveWriteAuthorized || result.InstallationAuthorized ||
		result.ModActivationAuthorized || result.AutomaticModDeletionAuthorized ||
		result.LOOTApplyAuthorized || result.LoadOrderApplyAuthorized ||
		result.FormalProfileWriteAuthorized || result.CapacityConsumptionAuthorized ||
		result.ProcessTerminationAuthorized || result.ShaderOrPostprocessInjectionAuthorized ||
		result.CloudAutomaticInvocationAuthorized || result.Event182Authorized ||
		result.ProductionMergeAuthorized || result.PublicReleaseAuthorized ||
		result.SourcePromotionAuthorized
}

func adaptiveExecutionBlockadeIdentity(result AdaptiveExecutionBlockade) string {
	result.BindingSHA256 = ""
	return adaptiveExecutionBlockadeValueSHA256(result)
}

func adaptiveExecutionBlockadeValueSHA256(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	return sha256Upper(raw)
}
