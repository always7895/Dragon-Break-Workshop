package acquisitionmanifest

import (
	"encoding/json"
	"fmt"
	"reflect"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/proposalpipeline"
)

const AdaptiveTrustedManifestSchemaVersion = "modops.post-event181-acquisition-manifest-adaptive-admission.v1"

type AdaptiveTrustedManifest struct {
	SchemaVersion                  string `json:"schema_version"`
	AdmissionSHA256                string `json:"admission_sha256"`
	EnvelopeSHA256                 string `json:"envelope_sha256"`
	AdaptiveProposalSHA256         string `json:"adaptive_proposal_sha256"`
	LegacyProposalDocumentSHA256   string `json:"legacy_proposal_document_sha256"`
	SelectionDocumentSHA256        string `json:"selection_document_sha256"`
	AcquisitionManifestSHA256      string `json:"acquisition_manifest_sha256"`
	EvaluationUnix                 int64  `json:"evaluation_unix"`
	Manifest                       Result `json:"manifest"`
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
	BindingSHA256                  string `json:"binding_sha256"`
}

func BuildAdaptiveTrustedManifest(
	admission proposalpipeline.AdaptiveTrustedAdmission,
	envelope modlistplanner.AdaptiveTrustedProposalEnvelope,
	binding modlistplanner.AdaptiveAdmissionEvidenceTrustBinding,
	profile hardwareprofile.Profile,
	catalog modlistplanner.Catalog,
	request modlistplanner.AdaptiveRequest,
	evidence []modlistplanner.AdaptiveEvidence,
	adaptiveProposal modlistplanner.AdaptiveProposal,
	evaluationUnix int64,
	proposalBytes, selectionBytes []byte,
) (AdaptiveTrustedManifest, error) {
	if err := proposalpipeline.ValidateAdaptiveTrustedAdmission(admission, envelope, binding, profile, catalog, request, evidence, adaptiveProposal, evaluationUnix); err != nil {
		return AdaptiveTrustedManifest{}, fmt.Errorf("adaptive trusted admission: %w", err)
	}
	if err := jsonx.ValidateUniqueObjectKeys(proposalBytes, true); err != nil {
		return AdaptiveTrustedManifest{}, fmt.Errorf("legacy proposal JSON ambiguity: %w", err)
	}
	if err := jsonx.ValidateUniqueObjectKeys(selectionBytes, true); err != nil {
		return AdaptiveTrustedManifest{}, fmt.Errorf("selection JSON ambiguity: %w", err)
	}
	var legacy proposalpipeline.Result
	if err := decodeStrict("proposal pipeline result", proposalBytes, &legacy); err != nil {
		return AdaptiveTrustedManifest{}, err
	}
	legacyIDs, err := canonicalAdaptiveManifestSelectedIDs(legacy.Proposal.Selected)
	if err != nil {
		return AdaptiveTrustedManifest{}, fmt.Errorf("legacy proposal selection: %w", err)
	}
	adaptiveIDs, err := canonicalAdaptiveManifestSelectedIDs(adaptiveProposal.Selected)
	if err != nil {
		return AdaptiveTrustedManifest{}, fmt.Errorf("adaptive proposal selection: %w", err)
	}
	if !reflect.DeepEqual(legacyIDs, adaptiveIDs) {
		return AdaptiveTrustedManifest{}, fmt.Errorf("legacy and adaptive proposal selections drifted")
	}
	manifest, err := Build(proposalBytes, selectionBytes)
	if err != nil {
		return AdaptiveTrustedManifest{}, err
	}
	if admission.AdmissionSHA256 == "" || admission.ProposalSHA256 != adaptiveProposal.ProposalSHA256 ||
		manifest.ProposalSHA256 != sha256Upper(proposalBytes) || manifest.FileSelectionSHA256 != sha256Upper(selectionBytes) {
		return AdaptiveTrustedManifest{}, fmt.Errorf("adaptive admission or acquisition input identity drifted")
	}
	result := AdaptiveTrustedManifest{
		SchemaVersion:                AdaptiveTrustedManifestSchemaVersion,
		AdmissionSHA256:              admission.AdmissionSHA256,
		EnvelopeSHA256:               admission.EnvelopeSHA256,
		AdaptiveProposalSHA256:       adaptiveProposal.ProposalSHA256,
		LegacyProposalDocumentSHA256: manifest.ProposalSHA256,
		SelectionDocumentSHA256:      manifest.FileSelectionSHA256,
		AcquisitionManifestSHA256:    hashAdaptiveTrustedManifestValue(manifest),
		EvaluationUnix:               evaluationUnix,
		Manifest:                     manifest,
		DevelopmentOnly:              true,
		ProposalOnly:                 true,
		ReadOnly:                     true,
	}
	result.BindingSHA256 = adaptiveTrustedManifestIdentity(result)
	return result, nil
}

func ValidateAdaptiveTrustedManifest(
	result AdaptiveTrustedManifest,
	admission proposalpipeline.AdaptiveTrustedAdmission,
	envelope modlistplanner.AdaptiveTrustedProposalEnvelope,
	binding modlistplanner.AdaptiveAdmissionEvidenceTrustBinding,
	profile hardwareprofile.Profile,
	catalog modlistplanner.Catalog,
	request modlistplanner.AdaptiveRequest,
	evidence []modlistplanner.AdaptiveEvidence,
	adaptiveProposal modlistplanner.AdaptiveProposal,
	evaluationUnix int64,
	proposalBytes, selectionBytes []byte,
) error {
	expected, err := BuildAdaptiveTrustedManifest(admission, envelope, binding, profile, catalog, request, evidence, adaptiveProposal, evaluationUnix, proposalBytes, selectionBytes)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.BindingSHA256 == "" ||
		result.BindingSHA256 != adaptiveTrustedManifestIdentity(result) ||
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
		return fmt.Errorf("adaptive trusted acquisition manifest identity or authority drifted")
	}
	return nil
}

func canonicalAdaptiveManifestSelectedIDs(selected []modlistplanner.SelectedMod) ([]string, error) {
	if len(selected) == 0 {
		return nil, fmt.Errorf("selected set is empty")
	}
	ids := make([]string, len(selected))
	for index, item := range selected {
		ids[index] = strings.TrimSpace(item.ID)
		if ids[index] == "" {
			return nil, fmt.Errorf("selected candidate ID is empty")
		}
	}
	sort.Strings(ids)
	for index := 1; index < len(ids); index++ {
		if ids[index] == ids[index-1] {
			return nil, fmt.Errorf("selected candidate ID is duplicated")
		}
	}
	return ids, nil
}

func hashAdaptiveTrustedManifestValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	return sha256Upper(raw)
}

func adaptiveTrustedManifestIdentity(result AdaptiveTrustedManifest) string {
	result.BindingSHA256 = ""
	return hashAdaptiveTrustedManifestValue(result)
}
