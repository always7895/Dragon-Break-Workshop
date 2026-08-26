package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"sort"
	"strings"
)

const (
	RuntimeEvidenceManualCaptureBundleSchemaVersion = "modops.event142-manual-local-evidence-capture-bundle.v1"

	RuntimeEvidenceManualCaptureKindReviewedExport      = "reviewed_export_digest"
	RuntimeEvidenceManualCaptureKindOSObserverSnapshot  = "os_observer_snapshot_digest"
	RuntimeEvidenceManualCaptureKindRuntimeCanaryReview = "runtime_canary_attestation_digest"
)

type RuntimeEvidenceManualCaptureItem struct {
	Requirement                           string   `json:"requirement"`
	EvidenceSource                        string   `json:"evidence_source"`
	EvidenceKind                          string   `json:"evidence_kind"`
	CollectorReadOnly                     bool     `json:"collector_read_only"`
	ManualOperatorRuntimeActionRequired   bool     `json:"manual_operator_runtime_action_required"`
	CandidateActivationRequired           bool     `json:"candidate_activation_required"`
	FilesystemMutationRequired            bool     `json:"filesystem_mutation_required"`
	CapturePermittedUnderStandingBoundary bool     `json:"capture_permitted_under_standing_boundary"`
	SeparateLocalAuthorizationRequired    bool     `json:"separate_local_authorization_required"`
	EvidenceSpecificationOnly             bool     `json:"evidence_specification_only"`
	EvidencePayloadAccepted               bool     `json:"evidence_payload_accepted"`
	EvidenceDigestRequired                bool     `json:"evidence_digest_required"`
	EvidenceByteSizeRequired              bool     `json:"evidence_byte_size_required"`
	EvidenceTimestampRequired             bool     `json:"evidence_timestamp_required"`
	PrivacyRedactionRequired              bool     `json:"privacy_redaction_required"`
	LocalPathSerializationForbidden       bool     `json:"local_path_serialization_forbidden"`
	HostIdentitySerializationForbidden    bool     `json:"host_identity_serialization_forbidden"`
	SecretMaterialForbidden               bool     `json:"secret_material_forbidden"`
	BlockerCodes                          []string `json:"blocker_codes"`
}

type RuntimeEvidenceManualCaptureBundle struct {
	SchemaVersion                          string                             `json:"schema_version"`
	RuntimeEvidenceHandoffSHA256           string                             `json:"runtime_evidence_handoff_sha256"`
	CollectorProvenanceSHA256              string                             `json:"collector_provenance_sha256"`
	CollectorAdmissionSHA256               string                             `json:"collector_admission_sha256"`
	CaptureRequestSHA256                   string                             `json:"capture_request_sha256"`
	AuthorizationSHA256                    string                             `json:"authorization_sha256"`
	AuthorizationAdmissionSHA256           string                             `json:"authorization_admission_sha256"`
	ManualFeasibilityBundleSHA256          string                             `json:"manual_feasibility_bundle_sha256"`
	Items                                  []RuntimeEvidenceManualCaptureItem `json:"items"`
	ObservationCoverageComplete            bool                               `json:"observation_coverage_complete"`
	BlockedObservationCount                int                                `json:"blocked_observation_count"`
	CaptureReadyUnderStandingBoundary      bool                               `json:"capture_ready_under_standing_boundary"`
	CaptureAttemptAuthorized               bool                               `json:"capture_attempt_authorized"`
	ExecutionInstructionEmissionAuthorized bool                               `json:"execution_instruction_emission_authorized"`
	EvidencePayloadIngestionAuthorized     bool                               `json:"evidence_payload_ingestion_authorized"`
	CollectorExecutionAuthorized           bool                               `json:"collector_execution_authorized"`
	ManualOperatorRuntimeActionAuthorized  bool                               `json:"manual_operator_runtime_action_authorized"`
	GameOrMO2ReadAuthorized                bool                               `json:"game_or_mo2_read_authorized"`
	FilesystemWriteAuthorized              bool                               `json:"filesystem_write_authorized"`
	ModActivationAuthorized                bool                               `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool                               `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool                               `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool                               `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool                               `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool                               `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocationAuthorized     bool                               `json:"cloud_automatic_invocation_authorized"`
	RealRuntimeQualificationEstablished    bool                               `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed             bool                               `json:"real_runtime_capacity_claimed"`
	DevelopmentEvidenceOnly                bool                               `json:"development_evidence_only"`
	ProductionScopeIncluded                bool                               `json:"production_scope_included"`
	BundleSHA256                           string                             `json:"bundle_sha256"`
}

// BuildEvent142ManualLocalEvidenceCaptureBundle converts the independently
// validated manual-feasibility result into a deterministic evidence
// specification bundle. The bundle describes what a later, separately
// authorized local evidence gate would need to prove. It emits no execution
// instructions, accepts no evidence payloads, performs no collector/runtime
// action, and grants no authority to read or mutate Game/MO2 state.
func BuildEvent142ManualLocalEvidenceCaptureBundle(
	handoff RuntimeEvidenceHandoff,
	provenance RuntimeEvidenceCollectorProvenance,
	collectorAdmission RuntimeEvidenceCollectorContractAdmission,
	request RuntimeEvidenceCaptureRequest,
	authorization RuntimeEvidenceCaptureAuthorizationEvidence,
	authorizationAdmission RuntimeEvidenceCaptureAuthorizationAdmission,
	feasibility RuntimeEvidenceManualFeasibilityBundle,
) (RuntimeEvidenceManualCaptureBundle, error) {
	expectedFeasibility, err := BuildEvent142ManualLocalEvidenceFeasibilityBundle(handoff, provenance, collectorAdmission, request, authorization, authorizationAdmission)
	if err != nil {
		return RuntimeEvidenceManualCaptureBundle{}, fmt.Errorf("manual feasibility reconstruction: %w", err)
	}
	if !reflect.DeepEqual(feasibility, expectedFeasibility) {
		return RuntimeEvidenceManualCaptureBundle{}, fmt.Errorf("manual feasibility bundle does not match exact validated reconstruction")
	}
	if !feasibility.ObservationCoverageComplete || len(feasibility.Observations) == 0 {
		return RuntimeEvidenceManualCaptureBundle{}, fmt.Errorf("manual feasibility observation coverage is incomplete")
	}
	if feasibility.CollectorExecutionAuthorized || feasibility.ManualOperatorRuntimeActionAuthorized || feasibility.GameOrMO2ReadAuthorized || feasibility.FilesystemWriteAuthorized || feasibility.ModActivationAuthorized || feasibility.LOOTExecutionAuthorized || feasibility.LoadOrderApplyAuthorized || feasibility.AutomaticReplacementAuthorized || feasibility.AutomaticDeletionAuthorized || feasibility.RuntimeSupervisorIntegrationAuthorized || feasibility.CloudAutomaticInvocationAuthorized || feasibility.RealRuntimeQualificationEstablished || feasibility.RealRuntimeCapacityClaimed || feasibility.ProductionScopeIncluded {
		return RuntimeEvidenceManualCaptureBundle{}, fmt.Errorf("manual feasibility bundle widens the standing safety boundary")
	}

	items := make([]RuntimeEvidenceManualCaptureItem, 0, len(feasibility.Observations))
	blocked := 0
	for _, observation := range feasibility.Observations {
		kind, err := manualCaptureEvidenceKind(observation.EvidenceSource)
		if err != nil {
			return RuntimeEvidenceManualCaptureBundle{}, err
		}
		item := RuntimeEvidenceManualCaptureItem{
			Requirement:                           observation.Requirement,
			EvidenceSource:                        observation.EvidenceSource,
			EvidenceKind:                          kind,
			CollectorReadOnly:                     observation.CollectorReadOnly,
			ManualOperatorRuntimeActionRequired:   observation.ManualOperatorRuntimeActionRequired,
			CandidateActivationRequired:           observation.CandidateActivationRequired,
			FilesystemMutationRequired:            observation.FilesystemMutationRequired,
			CapturePermittedUnderStandingBoundary: observation.FeasibleUnderStandingBoundary,
			SeparateLocalAuthorizationRequired:    true,
			EvidenceSpecificationOnly:             true,
			EvidenceDigestRequired:                true,
			EvidenceByteSizeRequired:              true,
			EvidenceTimestampRequired:             true,
			PrivacyRedactionRequired:              true,
			LocalPathSerializationForbidden:       true,
			HostIdentitySerializationForbidden:    true,
			SecretMaterialForbidden:               true,
			BlockerCodes:                          append([]string(nil), observation.BlockerCodes...),
		}
		sort.Strings(item.BlockerCodes)
		if !item.CapturePermittedUnderStandingBoundary {
			blocked++
		}
		items = append(items, item)
	}
	sort.Slice(items, func(i, j int) bool {
		return items[i].Requirement < items[j].Requirement
	})

	bundle := RuntimeEvidenceManualCaptureBundle{
		SchemaVersion:                     RuntimeEvidenceManualCaptureBundleSchemaVersion,
		RuntimeEvidenceHandoffSHA256:      handoff.HandoffSHA256,
		CollectorProvenanceSHA256:         provenance.ProvenanceSHA256,
		CollectorAdmissionSHA256:          collectorAdmission.AdmissionSHA256,
		CaptureRequestSHA256:              request.RequestSHA256,
		AuthorizationSHA256:               authorization.AuthorizationSHA256,
		AuthorizationAdmissionSHA256:      authorizationAdmission.AdmissionSHA256,
		ManualFeasibilityBundleSHA256:     feasibility.BundleSHA256,
		Items:                             items,
		ObservationCoverageComplete:       len(items) == len(feasibility.Observations),
		BlockedObservationCount:           blocked,
		CaptureReadyUnderStandingBoundary: blocked == 0 && len(items) > 0,
		DevelopmentEvidenceOnly:           true,
	}
	if bundle.CaptureReadyUnderStandingBoundary != feasibility.CaptureReadyUnderStandingBoundary {
		return RuntimeEvidenceManualCaptureBundle{}, fmt.Errorf("capture readiness diverges from validated feasibility")
	}
	bundle.BundleSHA256 = runtimeEvidenceManualCaptureBundleIdentity(bundle)
	return bundle, nil
}

func manualCaptureEvidenceKind(source string) (string, error) {
	switch source {
	case RuntimeEvidenceSourceManualReviewedExport:
		return RuntimeEvidenceManualCaptureKindReviewedExport, nil
	case RuntimeEvidenceSourceReadOnlyOSObserver:
		return RuntimeEvidenceManualCaptureKindOSObserverSnapshot, nil
	case RuntimeEvidenceSourceManualRuntimeCanary:
		return RuntimeEvidenceManualCaptureKindRuntimeCanaryReview, nil
	default:
		return "", fmt.Errorf("unsupported manual capture evidence source %q", source)
	}
}

func runtimeEvidenceManualCaptureBundleIdentity(bundle RuntimeEvidenceManualCaptureBundle) string {
	copyBundle := bundle
	copyBundle.BundleSHA256 = ""
	copyBundle.Items = append([]RuntimeEvidenceManualCaptureItem(nil), bundle.Items...)
	for index := range copyBundle.Items {
		copyBundle.Items[index].BlockerCodes = append([]string(nil), copyBundle.Items[index].BlockerCodes...)
		sort.Strings(copyBundle.Items[index].BlockerCodes)
	}
	sort.Slice(copyBundle.Items, func(i, j int) bool {
		return copyBundle.Items[i].Requirement < copyBundle.Items[j].Requirement
	})
	encoded, err := json.Marshal(copyBundle)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
