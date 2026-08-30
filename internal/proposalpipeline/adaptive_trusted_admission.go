package proposalpipeline

import (
	"encoding/json"
	"fmt"
	"reflect"

	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
)

const AdaptiveTrustedAdmissionSchemaVersion = "modops.post-event181-adaptive-proposal-pipeline-admission.v1"

type AdaptiveTrustedAdmission struct {
	SchemaVersion                  string `json:"schema_version"`
	EnvelopeSHA256                 string `json:"envelope_sha256"`
	ProposalSHA256                 string `json:"proposal_sha256"`
	SemanticInputSHA256            string `json:"semantic_input_sha256"`
	EvidenceTrustBindingSHA256     string `json:"evidence_trust_binding_sha256"`
	EvaluationUnix                 int64  `json:"evaluation_unix"`
	DevelopmentOnly                bool   `json:"development_only"`
	ProposalOnly                   bool   `json:"proposal_only"`
	ReadOnly                       bool   `json:"read_only"`
	ProviderCallsAuthorized        bool   `json:"provider_calls_authorized"`
	DownloadAuthorized             bool   `json:"download_authorized"`
	RuntimeActionAuthorized        bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized       bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized         bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized        bool   `json:"runtime_launch_authorized"`
	GameOrMO2AccessAuthorized      bool   `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized   bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized  bool   `json:"config_or_driver_write_authorized"`
	InstallationAuthorized         bool   `json:"installation_authorized"`
	ModActivationAuthorized        bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized            bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized       bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized   bool   `json:"formal_profile_write_authorized"`
	CapacityConsumptionAuthorized  bool   `json:"capacity_consumption_authorized"`
	Event182Authorized             bool   `json:"event182_authorized"`
	ProductionMergeAuthorized      bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized        bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized      bool   `json:"source_promotion_authorized"`
	AdmissionSHA256                string `json:"admission_sha256"`
}

func BuildAdaptiveTrustedAdmission(
	envelope modlistplanner.AdaptiveTrustedProposalEnvelope,
	binding modlistplanner.AdaptiveAdmissionEvidenceTrustBinding,
	profile hardwareprofile.Profile,
	catalog modlistplanner.Catalog,
	request modlistplanner.AdaptiveRequest,
	evidence []modlistplanner.AdaptiveEvidence,
	proposal modlistplanner.AdaptiveProposal,
	evaluationUnix int64,
) (AdaptiveTrustedAdmission, error) {
	if err := modlistplanner.ValidateAdaptiveTrustedProposalEnvelope(envelope, binding, profile, catalog, request, evidence, proposal, evaluationUnix); err != nil {
		return AdaptiveTrustedAdmission{}, fmt.Errorf("trusted adaptive proposal envelope: %w", err)
	}
	if envelope.ProposalSHA256 != proposal.ProposalSHA256 ||
		envelope.SemanticInputSHA256 != proposal.SemanticInputSHA256 ||
		envelope.EvidenceTrustBindingSHA256 != binding.BindingSHA256 ||
		envelope.EvaluationUnix != evaluationUnix || !envelope.DevelopmentOnly ||
		!envelope.ProposalOnly || !envelope.ReadOnly || envelope.EnvelopeSHA256 == "" {
		return AdaptiveTrustedAdmission{}, fmt.Errorf("adaptive proposal admission identity or safety boundary drifted")
	}
	admission := AdaptiveTrustedAdmission{
		SchemaVersion:              AdaptiveTrustedAdmissionSchemaVersion,
		EnvelopeSHA256:             envelope.EnvelopeSHA256,
		ProposalSHA256:             proposal.ProposalSHA256,
		SemanticInputSHA256:        proposal.SemanticInputSHA256,
		EvidenceTrustBindingSHA256: binding.BindingSHA256,
		EvaluationUnix:             evaluationUnix,
		DevelopmentOnly:            true,
		ProposalOnly:               true,
		ReadOnly:                   true,
	}
	admission.AdmissionSHA256 = adaptiveTrustedAdmissionIdentity(admission)
	return admission, nil
}

func ValidateAdaptiveTrustedAdmission(
	admission AdaptiveTrustedAdmission,
	envelope modlistplanner.AdaptiveTrustedProposalEnvelope,
	binding modlistplanner.AdaptiveAdmissionEvidenceTrustBinding,
	profile hardwareprofile.Profile,
	catalog modlistplanner.Catalog,
	request modlistplanner.AdaptiveRequest,
	evidence []modlistplanner.AdaptiveEvidence,
	proposal modlistplanner.AdaptiveProposal,
	evaluationUnix int64,
) error {
	expected, err := BuildAdaptiveTrustedAdmission(envelope, binding, profile, catalog, request, evidence, proposal, evaluationUnix)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(admission, expected) || admission.AdmissionSHA256 == "" ||
		admission.AdmissionSHA256 != adaptiveTrustedAdmissionIdentity(admission) ||
		admission.ProviderCallsAuthorized || admission.DownloadAuthorized ||
		admission.RuntimeActionAuthorized || admission.RuntimeCaptureAuthorized ||
		admission.RuntimeInputAuthorized || admission.RuntimeLaunchAuthorized ||
		admission.GameOrMO2AccessAuthorized || admission.FilesystemMutationAuthorized ||
		admission.ConfigOrDriverWriteAuthorized || admission.InstallationAuthorized ||
		admission.ModActivationAuthorized || admission.AutomaticModDeletionAuthorized ||
		admission.LOOTApplyAuthorized || admission.LoadOrderApplyAuthorized ||
		admission.FormalProfileWriteAuthorized || admission.CapacityConsumptionAuthorized ||
		admission.Event182Authorized || admission.ProductionMergeAuthorized ||
		admission.PublicReleaseAuthorized || admission.SourcePromotionAuthorized {
		return fmt.Errorf("adaptive trusted admission identity or authority drifted")
	}
	return nil
}

func adaptiveTrustedAdmissionIdentity(admission AdaptiveTrustedAdmission) string {
	admission.AdmissionSHA256 = ""
	raw, err := json.Marshal(admission)
	if err != nil {
		panic(err)
	}
	return sha256Upper(raw)
}
