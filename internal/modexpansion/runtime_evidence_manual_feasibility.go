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
	RuntimeEvidenceManualFeasibilityBundleSchemaVersion = "modops.event142-manual-local-evidence-feasibility-bundle.v1"

	RuntimeEvidenceSourceManualReviewedExport = "manual_reviewed_export"
	RuntimeEvidenceSourceReadOnlyOSObserver   = "read_only_os_observer"
	RuntimeEvidenceSourceManualRuntimeCanary  = "manual_runtime_canary"

	RuntimeEvidenceBlockerStandingRuntimeAction = "standing_boundary_runtime_action_forbidden"
	RuntimeEvidenceBlockerStandingFilesystem    = "standing_boundary_filesystem_mutation_forbidden"
	RuntimeEvidenceBlockerStandingModActivation = "standing_boundary_mod_activation_forbidden"
)

type RuntimeEvidenceObservationFeasibility struct {
	Requirement                           string   `json:"requirement"`
	EvidenceSource                        string   `json:"evidence_source"`
	CollectorReadOnly                     bool     `json:"collector_read_only"`
	ManualEvidenceProvisionRequired       bool     `json:"manual_evidence_provision_required"`
	ManualOperatorRuntimePresenceRequired bool     `json:"manual_operator_runtime_presence_required"`
	ManualOperatorRuntimeActionRequired   bool     `json:"manual_operator_runtime_action_required"`
	CandidateActivationRequired           bool     `json:"candidate_activation_required"`
	GameOrMO2ReadRequired                 bool     `json:"game_or_mo2_read_required"`
	FilesystemMutationRequired            bool     `json:"filesystem_mutation_required"`
	NetworkRequired                       bool     `json:"network_required"`
	FeasibleUnderStandingBoundary         bool     `json:"feasible_under_standing_boundary"`
	BlockerCodes                          []string `json:"blocker_codes"`
}

type RuntimeEvidenceManualFeasibilityBundle struct {
	SchemaVersion                          string                                  `json:"schema_version"`
	RuntimeEvidenceHandoffSHA256           string                                  `json:"runtime_evidence_handoff_sha256"`
	CollectorProvenanceSHA256              string                                  `json:"collector_provenance_sha256"`
	CollectorAdmissionSHA256               string                                  `json:"collector_admission_sha256"`
	CaptureRequestSHA256                   string                                  `json:"capture_request_sha256"`
	AuthorizationSHA256                    string                                  `json:"authorization_sha256"`
	AuthorizationAdmissionSHA256           string                                  `json:"authorization_admission_sha256"`
	Observations                           []RuntimeEvidenceObservationFeasibility `json:"observations"`
	ObservationCoverageComplete            bool                                    `json:"observation_coverage_complete"`
	FeasibleObservationCount               int                                     `json:"feasible_observation_count"`
	BlockedObservationCount                int                                     `json:"blocked_observation_count"`
	CaptureReadyUnderStandingBoundary      bool                                    `json:"capture_ready_under_standing_boundary"`
	CollectorExecutionAuthorized           bool                                    `json:"collector_execution_authorized"`
	ManualOperatorRuntimeActionAuthorized  bool                                    `json:"manual_operator_runtime_action_authorized"`
	GameOrMO2ReadAuthorized                bool                                    `json:"game_or_mo2_read_authorized"`
	FilesystemWriteAuthorized              bool                                    `json:"filesystem_write_authorized"`
	ModActivationAuthorized                bool                                    `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool                                    `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool                                    `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool                                    `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool                                    `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool                                    `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocationAuthorized     bool                                    `json:"cloud_automatic_invocation_authorized"`
	RealRuntimeQualificationEstablished    bool                                    `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed             bool                                    `json:"real_runtime_capacity_claimed"`
	DevelopmentEvidenceOnly                bool                                    `json:"development_evidence_only"`
	ProductionScopeIncluded                bool                                    `json:"production_scope_included"`
	BundleSHA256                           string                                  `json:"bundle_sha256"`
}

// BuildEvent142ManualLocalEvidenceFeasibilityBundle determines whether the
// exact validated runtime-evidence observation requirements can be satisfied
// without widening the standing Event90 development-only safety boundary. It
// reconstructs the collector/request/authorization chain and emits planning
// metadata only. It does not execute a collector, perform runtime actions,
// touch Game/MO2 state, mutate files, activate MODs, run LOOT, apply load order,
// or establish real-runtime qualification or capacity.
func BuildEvent142ManualLocalEvidenceFeasibilityBundle(
	handoff RuntimeEvidenceHandoff,
	provenance RuntimeEvidenceCollectorProvenance,
	collectorAdmission RuntimeEvidenceCollectorContractAdmission,
	request RuntimeEvidenceCaptureRequest,
	authorization RuntimeEvidenceCaptureAuthorizationEvidence,
	authorizationAdmission RuntimeEvidenceCaptureAuthorizationAdmission,
) (RuntimeEvidenceManualFeasibilityBundle, error) {
	expectedRequest, err := BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, collectorAdmission)
	if err != nil {
		return RuntimeEvidenceManualFeasibilityBundle{}, fmt.Errorf("capture request reconstruction: %w", err)
	}
	if !reflect.DeepEqual(request, expectedRequest) {
		return RuntimeEvidenceManualFeasibilityBundle{}, fmt.Errorf("capture request does not match exact validated reconstruction")
	}
	expectedAuthorizationAdmission, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err != nil {
		return RuntimeEvidenceManualFeasibilityBundle{}, fmt.Errorf("capture authorization reconstruction: %w", err)
	}
	if !reflect.DeepEqual(authorizationAdmission, expectedAuthorizationAdmission) {
		return RuntimeEvidenceManualFeasibilityBundle{}, fmt.Errorf("capture authorization admission does not match exact validated reconstruction")
	}
	if authorizationAdmission.CaptureAuthorized || authorizationAdmission.CollectorExecutionAuthorized || authorizationAdmission.LocalRuntimeObservationAuthorized || authorizationAdmission.RuntimeActionAuthorized || authorizationAdmission.FilesystemWriteAuthorized || authorizationAdmission.ModActivationAuthorized || authorizationAdmission.LOOTExecutionAuthorized || authorizationAdmission.LoadOrderApplyAuthorized || authorizationAdmission.AutomaticReplacementAuthorized || authorizationAdmission.AutomaticDeletionAuthorized || authorizationAdmission.RuntimeSupervisorIntegrationAuthorized || authorizationAdmission.CloudAutomaticInvocationAuthorized || authorizationAdmission.ProductionScopeIncluded {
		return RuntimeEvidenceManualFeasibilityBundle{}, fmt.Errorf("authorization admission widens the standing safety boundary")
	}

	requirements := append([]string(nil), request.ObservationRequirements...)
	sort.Strings(requirements)
	observations := make([]RuntimeEvidenceObservationFeasibility, 0, len(requirements))
	feasibleCount := 0
	for _, requirement := range requirements {
		observation, err := classifyRuntimeEvidenceObservationFeasibility(requirement)
		if err != nil {
			return RuntimeEvidenceManualFeasibilityBundle{}, err
		}
		if observation.FeasibleUnderStandingBoundary {
			feasibleCount++
		}
		observations = append(observations, observation)
	}
	blockedCount := len(observations) - feasibleCount
	bundle := RuntimeEvidenceManualFeasibilityBundle{
		SchemaVersion:                     RuntimeEvidenceManualFeasibilityBundleSchemaVersion,
		RuntimeEvidenceHandoffSHA256:      handoff.HandoffSHA256,
		CollectorProvenanceSHA256:         provenance.ProvenanceSHA256,
		CollectorAdmissionSHA256:          collectorAdmission.AdmissionSHA256,
		CaptureRequestSHA256:              request.RequestSHA256,
		AuthorizationSHA256:               authorization.AuthorizationSHA256,
		AuthorizationAdmissionSHA256:      authorizationAdmission.AdmissionSHA256,
		Observations:                      observations,
		ObservationCoverageComplete:       len(observations) == len(requirements) && len(observations) > 0,
		FeasibleObservationCount:          feasibleCount,
		BlockedObservationCount:           blockedCount,
		CaptureReadyUnderStandingBoundary: blockedCount == 0 && len(observations) > 0,
		DevelopmentEvidenceOnly:           true,
	}
	bundle.BundleSHA256 = runtimeEvidenceManualFeasibilityBundleIdentity(bundle)
	return bundle, nil
}

func classifyRuntimeEvidenceObservationFeasibility(requirement string) (RuntimeEvidenceObservationFeasibility, error) {
	observation := RuntimeEvidenceObservationFeasibility{
		Requirement:       requirement,
		CollectorReadOnly: true,
	}
	switch requirement {
	case "critical_error_scan":
		observation.EvidenceSource = RuntimeEvidenceSourceManualReviewedExport
		observation.ManualEvidenceProvisionRequired = true
		observation.ManualOperatorRuntimePresenceRequired = true
		observation.ManualOperatorRuntimeActionRequired = true
		observation.CandidateActivationRequired = true
	case "resource_pressure_observation":
		observation.EvidenceSource = RuntimeEvidenceSourceReadOnlyOSObserver
		observation.ManualOperatorRuntimePresenceRequired = true
		observation.ManualOperatorRuntimeActionRequired = true
		observation.CandidateActivationRequired = true
	case "rollback_recovery_check":
		observation.EvidenceSource = RuntimeEvidenceSourceManualRuntimeCanary
		observation.ManualOperatorRuntimeActionRequired = true
		observation.CandidateActivationRequired = true
		observation.FilesystemMutationRequired = true
	case "save_load_smoke":
		observation.EvidenceSource = RuntimeEvidenceSourceManualRuntimeCanary
		observation.ManualOperatorRuntimePresenceRequired = true
		observation.ManualOperatorRuntimeActionRequired = true
		observation.CandidateActivationRequired = true
		observation.FilesystemMutationRequired = true
	case "startup_smoke":
		observation.EvidenceSource = RuntimeEvidenceSourceManualRuntimeCanary
		observation.ManualOperatorRuntimePresenceRequired = true
		observation.ManualOperatorRuntimeActionRequired = true
		observation.CandidateActivationRequired = true
	default:
		return RuntimeEvidenceObservationFeasibility{}, fmt.Errorf("unsupported observation requirement %q", requirement)
	}
	if observation.ManualOperatorRuntimeActionRequired {
		observation.BlockerCodes = append(observation.BlockerCodes, RuntimeEvidenceBlockerStandingRuntimeAction)
	}
	if observation.CandidateActivationRequired {
		observation.BlockerCodes = append(observation.BlockerCodes, RuntimeEvidenceBlockerStandingModActivation)
	}
	if observation.FilesystemMutationRequired {
		observation.BlockerCodes = append(observation.BlockerCodes, RuntimeEvidenceBlockerStandingFilesystem)
	}
	sort.Strings(observation.BlockerCodes)
	observation.FeasibleUnderStandingBoundary = len(observation.BlockerCodes) == 0 && !observation.GameOrMO2ReadRequired && !observation.NetworkRequired
	return observation, nil
}

func runtimeEvidenceManualFeasibilityBundleIdentity(bundle RuntimeEvidenceManualFeasibilityBundle) string {
	copyBundle := bundle
	copyBundle.BundleSHA256 = ""
	copyBundle.Observations = append([]RuntimeEvidenceObservationFeasibility(nil), bundle.Observations...)
	for index := range copyBundle.Observations {
		copyBundle.Observations[index].BlockerCodes = append([]string(nil), copyBundle.Observations[index].BlockerCodes...)
		sort.Strings(copyBundle.Observations[index].BlockerCodes)
	}
	sort.Slice(copyBundle.Observations, func(i, j int) bool {
		return copyBundle.Observations[i].Requirement < copyBundle.Observations[j].Requirement
	})
	encoded, err := json.Marshal(copyBundle)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
