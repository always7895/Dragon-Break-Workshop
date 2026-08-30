package modlistplanner

import (
	"fmt"
	"reflect"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

const AdaptiveTrustedProposalEnvelopeSchemaVersion = "modops.post-event181-adaptive-trusted-proposal-envelope.v1"

type AdaptiveTrustedProposalEnvelope struct {
	SchemaVersion                 string `json:"schema_version"`
	ProposalSHA256                string `json:"proposal_sha256"`
	SemanticInputSHA256           string `json:"semantic_input_sha256"`
	EvidenceTrustBindingSHA256    string `json:"evidence_trust_binding_sha256"`
	EvaluationUnix                int64  `json:"evaluation_unix"`
	DevelopmentOnly               bool   `json:"development_only"`
	ProposalOnly                  bool   `json:"proposal_only"`
	ReadOnly                      bool   `json:"read_only"`
	RuntimeActionAuthorized       bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized      bool   `json:"runtime_capture_authorized"`
	GameOrMO2AccessAuthorized     bool   `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized  bool   `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized bool   `json:"capacity_consumption_authorized"`
	Event182Authorized            bool   `json:"event182_authorized"`
	ProductionMergeAuthorized     bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized       bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized     bool   `json:"source_promotion_authorized"`
	EnvelopeSHA256                string `json:"envelope_sha256"`
}

func BuildAdaptiveTrustedProposalEnvelope(
	binding AdaptiveAdmissionEvidenceTrustBinding,
	profile hardwareprofile.Profile,
	catalog Catalog,
	request AdaptiveRequest,
	evidence []AdaptiveEvidence,
	proposal AdaptiveProposal,
	evaluationUnix int64,
) (AdaptiveTrustedProposalEnvelope, error) {
	if err := ValidateAdaptiveAdmissionEvidenceTrustBinding(binding, profile, catalog, request, evidence, proposal, evaluationUnix); err != nil {
		return AdaptiveTrustedProposalEnvelope{}, fmt.Errorf("adaptive admission evidence trust binding: %w", err)
	}
	if binding.ProposalSHA256 != proposal.ProposalSHA256 ||
		binding.SemanticInputSHA256 != proposal.SemanticInputSHA256 ||
		binding.EvaluationUnix != evaluationUnix ||
		!validUpperSHA256(binding.BindingSHA256) {
		return AdaptiveTrustedProposalEnvelope{}, fmt.Errorf("adaptive proposal trust identities drifted")
	}
	if !proposal.ProposalOnly || proposal.FormalProfileWrite || proposal.ModActivation || proposal.LOOTApply || proposal.LoadOrderApply || proposal.CloudAutoInvocation {
		return AdaptiveTrustedProposalEnvelope{}, fmt.Errorf("adaptive proposal widened execution or mutation authority")
	}
	if !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly ||
		binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized ||
		binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized ||
		binding.CapacityConsumptionAuthorized {
		return AdaptiveTrustedProposalEnvelope{}, fmt.Errorf("adaptive trust binding widened runtime authority")
	}
	envelope := AdaptiveTrustedProposalEnvelope{
		SchemaVersion:              AdaptiveTrustedProposalEnvelopeSchemaVersion,
		ProposalSHA256:             proposal.ProposalSHA256,
		SemanticInputSHA256:        proposal.SemanticInputSHA256,
		EvidenceTrustBindingSHA256: binding.BindingSHA256,
		EvaluationUnix:             evaluationUnix,
		DevelopmentOnly:            true,
		ProposalOnly:               true,
		ReadOnly:                   true,
	}
	envelope.EnvelopeSHA256 = adaptiveTrustedProposalEnvelopeIdentity(envelope)
	return envelope, nil
}

func ValidateAdaptiveTrustedProposalEnvelope(
	envelope AdaptiveTrustedProposalEnvelope,
	binding AdaptiveAdmissionEvidenceTrustBinding,
	profile hardwareprofile.Profile,
	catalog Catalog,
	request AdaptiveRequest,
	evidence []AdaptiveEvidence,
	proposal AdaptiveProposal,
	evaluationUnix int64,
) error {
	expected, err := BuildAdaptiveTrustedProposalEnvelope(binding, profile, catalog, request, evidence, proposal, evaluationUnix)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(envelope, expected) ||
		!validUpperSHA256(envelope.EnvelopeSHA256) ||
		envelope.RuntimeActionAuthorized || envelope.RuntimeCaptureAuthorized ||
		envelope.GameOrMO2AccessAuthorized || envelope.FilesystemMutationAuthorized ||
		envelope.CapacityConsumptionAuthorized || envelope.Event182Authorized ||
		envelope.ProductionMergeAuthorized || envelope.PublicReleaseAuthorized ||
		envelope.SourcePromotionAuthorized {
		return fmt.Errorf("adaptive trusted proposal envelope identity or safety boundary drifted")
	}
	return nil
}

func adaptiveTrustedProposalEnvelopeIdentity(envelope AdaptiveTrustedProposalEnvelope) string {
	envelope.EnvelopeSHA256 = ""
	return hashAdaptiveAdmissionTrustValue(envelope)
}
