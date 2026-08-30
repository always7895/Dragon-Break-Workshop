package downloadplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/nexusresolver"
	"skyrimmodops/supervisor/internal/proposalpipeline"
)

const AdaptiveTrustedPlanSchemaVersion = "modops.post-event181-download-plan-adaptive-trust-admission.v1"

type AdaptiveTrustedPlanInputs struct {
	Admission                    proposalpipeline.AdaptiveTrustedAdmission
	Envelope                     modlistplanner.AdaptiveTrustedProposalEnvelope
	AdaptiveEvidenceTrust        modlistplanner.AdaptiveAdmissionEvidenceTrustBinding
	HardwareProfile              hardwareprofile.Profile
	Catalog                      modlistplanner.Catalog
	AdaptiveRequest              modlistplanner.AdaptiveRequest
	AdaptiveEvidence             []modlistplanner.AdaptiveEvidence
	AdaptiveProposal             modlistplanner.AdaptiveProposal
	AdaptiveManifest             acquisitionmanifest.AdaptiveTrustedManifest
	ManifestEvidenceTrust        acquisitionmanifest.AcquisitionFileSelectionEvidenceTrustBinding
	LinkResolutionEvidenceTrust  nexusresolver.NexusLinkResolutionEvidenceTrustBinding
	ManifestEvaluationUnix       int64
	LinkResolutionEvaluationUnix int64
	ProposalBytes                []byte
	SelectionBytes               []byte
	ManifestBytes                []byte
	LinkResolutionBytes          []byte
}

type AdaptiveTrustedPlan struct {
	SchemaVersion                     string `json:"schema_version"`
	AdaptiveManifestBindingSHA256     string `json:"adaptive_manifest_binding_sha256"`
	AcquisitionManifestDocumentSHA256 string `json:"acquisition_manifest_document_sha256"`
	LinkResolutionTrustBindingSHA256  string `json:"link_resolution_trust_binding_sha256"`
	LinkResolutionDocumentSHA256      string `json:"link_resolution_document_sha256"`
	DownloadPlanSHA256                string `json:"download_plan_sha256"`
	ManifestEvaluationUnix            int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix      int64  `json:"link_resolution_evaluation_unix"`
	Plan                              Plan   `json:"plan"`
	DevelopmentOnly                   bool   `json:"development_only"`
	PlanOnly                          bool   `json:"plan_only"`
	ReadOnly                          bool   `json:"read_only"`
	ProviderCallsAuthorized           bool   `json:"provider_calls_authorized"`
	DownloadAuthorized                bool   `json:"download_authorized"`
	RuntimeActionAuthorized           bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized          bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized            bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized           bool   `json:"runtime_launch_authorized"`
	GameOrMO2AccessAuthorized         bool   `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized      bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized     bool   `json:"config_or_driver_write_authorized"`
	InstallationAuthorized            bool   `json:"installation_authorized"`
	ModActivationAuthorized           bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized    bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized               bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized          bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized      bool   `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized     bool   `json:"capacity_consumption_authorized"`
	Event182Authorized                bool   `json:"event182_authorized"`
	ProductionMergeAuthorized         bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized           bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized         bool   `json:"source_promotion_authorized"`
	BindingSHA256                     string `json:"binding_sha256"`
}

func BuildAdaptiveTrustedPlan(inputs AdaptiveTrustedPlanInputs) (AdaptiveTrustedPlan, error) {
	if inputs.ManifestEvaluationUnix <= 0 || inputs.LinkResolutionEvaluationUnix < inputs.ManifestEvaluationUnix {
		return AdaptiveTrustedPlan{}, fmt.Errorf("trusted download-plan evaluation chronology is invalid")
	}
	if err := acquisitionmanifest.ValidateAdaptiveTrustedManifest(
		inputs.AdaptiveManifest,
		inputs.Admission,
		inputs.Envelope,
		inputs.AdaptiveEvidenceTrust,
		inputs.HardwareProfile,
		inputs.Catalog,
		inputs.AdaptiveRequest,
		inputs.AdaptiveEvidence,
		inputs.AdaptiveProposal,
		inputs.ManifestEvaluationUnix,
		inputs.ProposalBytes,
		inputs.SelectionBytes,
	); err != nil {
		return AdaptiveTrustedPlan{}, fmt.Errorf("adaptive manifest prerequisite: %w", err)
	}
	var manifest acquisitionmanifest.Result
	if err := jsonx.DecodeOneUnique(inputs.ManifestBytes, &manifest, true, true); err != nil {
		return AdaptiveTrustedPlan{}, fmt.Errorf("acquisition manifest JSON ambiguity: %w", err)
	}
	if !reflect.DeepEqual(inputs.AdaptiveManifest.Manifest, manifest) ||
		inputs.AdaptiveManifest.LegacyProposalDocumentSHA256 != adaptiveTrustedPlanBytesSHA256(inputs.ProposalBytes) ||
		inputs.AdaptiveManifest.SelectionDocumentSHA256 != adaptiveTrustedPlanBytesSHA256(inputs.SelectionBytes) ||
		inputs.AdaptiveManifest.AcquisitionManifestSHA256 != adaptiveTrustedPlanValueSHA256(manifest) {
		return AdaptiveTrustedPlan{}, fmt.Errorf("adaptive manifest document or semantic identity drifted")
	}
	if err := nexusresolver.ValidateNexusLinkResolutionEvidenceTrustBinding(
		inputs.LinkResolutionEvidenceTrust,
		inputs.ProposalBytes,
		inputs.SelectionBytes,
		inputs.ManifestBytes,
		inputs.LinkResolutionBytes,
		inputs.ManifestEvidenceTrust,
		inputs.ManifestEvaluationUnix,
		inputs.LinkResolutionEvaluationUnix,
	); err != nil {
		return AdaptiveTrustedPlan{}, fmt.Errorf("link-resolution trust prerequisite: %w", err)
	}
	plan, err := Build(inputs.ManifestBytes, inputs.LinkResolutionBytes)
	if err != nil {
		return AdaptiveTrustedPlan{}, err
	}
	result := AdaptiveTrustedPlan{
		SchemaVersion:                     AdaptiveTrustedPlanSchemaVersion,
		AdaptiveManifestBindingSHA256:     inputs.AdaptiveManifest.BindingSHA256,
		AcquisitionManifestDocumentSHA256: adaptiveTrustedPlanBytesSHA256(inputs.ManifestBytes),
		LinkResolutionTrustBindingSHA256:  inputs.LinkResolutionEvidenceTrust.BindingSHA256,
		LinkResolutionDocumentSHA256:      adaptiveTrustedPlanBytesSHA256(inputs.LinkResolutionBytes),
		DownloadPlanSHA256:                adaptiveTrustedPlanValueSHA256(plan),
		ManifestEvaluationUnix:            inputs.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:      inputs.LinkResolutionEvaluationUnix,
		Plan:                              plan,
		DevelopmentOnly:                   true,
		PlanOnly:                          true,
		ReadOnly:                          true,
	}
	result.BindingSHA256 = adaptiveTrustedPlanIdentity(result)
	return result, nil
}

func ValidateAdaptiveTrustedPlan(result AdaptiveTrustedPlan, inputs AdaptiveTrustedPlanInputs) error {
	expected, err := BuildAdaptiveTrustedPlan(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.BindingSHA256 == "" ||
		result.BindingSHA256 != adaptiveTrustedPlanIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanOnly || !result.ReadOnly ||
		result.ProviderCallsAuthorized || result.DownloadAuthorized ||
		result.RuntimeActionAuthorized || result.RuntimeCaptureAuthorized ||
		result.RuntimeInputAuthorized || result.RuntimeLaunchAuthorized ||
		result.GameOrMO2AccessAuthorized || result.FilesystemMutationAuthorized ||
		result.ConfigOrDriverWriteAuthorized || result.InstallationAuthorized ||
		result.ModActivationAuthorized || result.AutomaticModDeletionAuthorized ||
		result.LOOTApplyAuthorized || result.LoadOrderApplyAuthorized ||
		result.FormalProfileWriteAuthorized || result.CapacityConsumptionAuthorized ||
		result.Event182Authorized || result.ProductionMergeAuthorized ||
		result.PublicReleaseAuthorized || result.SourcePromotionAuthorized {
		return fmt.Errorf("adaptive trusted download-plan identity or authority drifted")
	}
	return nil
}

func adaptiveTrustedPlanIdentity(result AdaptiveTrustedPlan) string {
	result.BindingSHA256 = ""
	return adaptiveTrustedPlanValueSHA256(result)
}

func adaptiveTrustedPlanValueSHA256(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	return adaptiveTrustedPlanBytesSHA256(raw)
}

func adaptiveTrustedPlanBytesSHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
