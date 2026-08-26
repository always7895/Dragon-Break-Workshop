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

const RuntimeEvidenceManualGateRequestSchemaVersion = "modops.event142-manual-local-runtime-gate-request.v1"

type RuntimeEvidenceManualGateRequest struct {
	SchemaVersion                          string   `json:"schema_version"`
	RuntimeEvidenceHandoffSHA256           string   `json:"runtime_evidence_handoff_sha256"`
	CollectorProvenanceSHA256              string   `json:"collector_provenance_sha256"`
	CollectorAdmissionSHA256               string   `json:"collector_admission_sha256"`
	CaptureRequestSHA256                   string   `json:"capture_request_sha256"`
	AuthorizationSHA256                    string   `json:"authorization_sha256"`
	AuthorizationAdmissionSHA256           string   `json:"authorization_admission_sha256"`
	ManualFeasibilityBundleSHA256          string   `json:"manual_feasibility_bundle_sha256"`
	ManualCaptureBundleSHA256              string   `json:"manual_capture_bundle_sha256"`
	ObservationRequirements                []string `json:"observation_requirements"`
	BlockedObservationCount                int      `json:"blocked_observation_count"`
	ManualOperatorRuntimeActionRequired    bool     `json:"manual_operator_runtime_action_required"`
	CandidateActivationRequired            bool     `json:"candidate_activation_required"`
	GameOrMO2ReadRequired                  bool     `json:"game_or_mo2_read_required"`
	FilesystemMutationRequired             bool     `json:"filesystem_mutation_required"`
	NetworkRequired                        bool     `json:"network_required"`
	SeparateExplicitHumanAuthorizationReq  bool     `json:"separate_explicit_human_authorization_required"`
	AuthorizationDecisionReady             bool     `json:"authorization_decision_ready"`
	BlockedByStandingSafetyBoundary        bool     `json:"blocked_by_standing_safety_boundary"`
	CaptureAttemptAuthorized               bool     `json:"capture_attempt_authorized"`
	ExecutionInstructionEmissionAuthorized bool     `json:"execution_instruction_emission_authorized"`
	CollectorExecutionAuthorized           bool     `json:"collector_execution_authorized"`
	ManualOperatorRuntimeActionAuthorized  bool     `json:"manual_operator_runtime_action_authorized"`
	GameOrMO2ReadAuthorized                bool     `json:"game_or_mo2_read_authorized"`
	FilesystemWriteAuthorized              bool     `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                bool     `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                 bool     `json:"network_calls_authorized"`
	ProcessTerminationAuthorized           bool     `json:"process_termination_authorized"`
	FormalProfileWriteAuthorized           bool     `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                bool     `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool     `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool     `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool     `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool     `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool     `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocationAuthorized     bool     `json:"cloud_automatic_invocation_authorized"`
	RealRuntimeQualificationEstablished    bool     `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed             bool     `json:"real_runtime_capacity_claimed"`
	DevelopmentEvidenceOnly                bool     `json:"development_evidence_only"`
	ProposalOnly                           bool     `json:"proposal_only"`
	ProductionScopeIncluded                bool     `json:"production_scope_included"`
	RequestSHA256                          string   `json:"request_sha256"`
}

// BuildEvent142ManualLocalRuntimeGateRequest derives the minimum typed scope a
// later local Windows evidence gate would have to consider from the exact
// validated manual-feasibility and capture-bundle chain. It is a request for a
// future authorization decision only. It emits no executable instructions,
// performs no collector or runtime action, grants no authority, and cannot
// establish runtime qualification or capacity.
func BuildEvent142ManualLocalRuntimeGateRequest(
	handoff RuntimeEvidenceHandoff,
	provenance RuntimeEvidenceCollectorProvenance,
	collectorAdmission RuntimeEvidenceCollectorContractAdmission,
	request RuntimeEvidenceCaptureRequest,
	authorization RuntimeEvidenceCaptureAuthorizationEvidence,
	authorizationAdmission RuntimeEvidenceCaptureAuthorizationAdmission,
	feasibility RuntimeEvidenceManualFeasibilityBundle,
	captureBundle RuntimeEvidenceManualCaptureBundle,
) (RuntimeEvidenceManualGateRequest, error) {
	expectedCaptureBundle, err := BuildEvent142ManualLocalEvidenceCaptureBundle(
		handoff,
		provenance,
		collectorAdmission,
		request,
		authorization,
		authorizationAdmission,
		feasibility,
	)
	if err != nil {
		return RuntimeEvidenceManualGateRequest{}, fmt.Errorf("manual capture bundle reconstruction: %w", err)
	}
	if !reflect.DeepEqual(captureBundle, expectedCaptureBundle) {
		return RuntimeEvidenceManualGateRequest{}, fmt.Errorf("manual capture bundle does not match exact validated reconstruction")
	}
	if captureBundle.CaptureReadyUnderStandingBoundary || captureBundle.CaptureAttemptAuthorized || captureBundle.ExecutionInstructionEmissionAuthorized || captureBundle.EvidencePayloadIngestionAuthorized || captureBundle.CollectorExecutionAuthorized || captureBundle.ManualOperatorRuntimeActionAuthorized || captureBundle.GameOrMO2ReadAuthorized || captureBundle.FilesystemWriteAuthorized || captureBundle.ModActivationAuthorized || captureBundle.LOOTExecutionAuthorized || captureBundle.LoadOrderApplyAuthorized || captureBundle.AutomaticReplacementAuthorized || captureBundle.AutomaticDeletionAuthorized || captureBundle.RuntimeSupervisorIntegrationAuthorized || captureBundle.CloudAutomaticInvocationAuthorized || captureBundle.RealRuntimeQualificationEstablished || captureBundle.RealRuntimeCapacityClaimed || captureBundle.ProductionScopeIncluded {
		return RuntimeEvidenceManualGateRequest{}, fmt.Errorf("manual capture bundle widens the standing safety boundary")
	}
	if !captureBundle.ObservationCoverageComplete || captureBundle.BlockedObservationCount <= 0 || len(captureBundle.Items) == 0 || captureBundle.BlockedObservationCount != len(captureBundle.Items) {
		return RuntimeEvidenceManualGateRequest{}, fmt.Errorf("manual capture bundle is not a complete fail-closed blocked surface")
	}
	if len(feasibility.Observations) != len(captureBundle.Items) {
		return RuntimeEvidenceManualGateRequest{}, fmt.Errorf("manual feasibility and capture-bundle observation coverage mismatch")
	}

	requirements := make([]string, 0, len(feasibility.Observations))
	manualRuntimeRequired := false
	activationRequired := false
	gameOrMO2ReadRequired := false
	filesystemMutationRequired := false
	networkRequired := false
	for index, observation := range feasibility.Observations {
		if index > 0 && observation.Requirement == feasibility.Observations[index-1].Requirement {
			return RuntimeEvidenceManualGateRequest{}, fmt.Errorf("duplicate feasibility observation %q", observation.Requirement)
		}
		if observation.FeasibleUnderStandingBoundary || len(observation.BlockerCodes) == 0 {
			return RuntimeEvidenceManualGateRequest{}, fmt.Errorf("observation %q unexpectedly became feasible under the standing boundary", observation.Requirement)
		}
		requirements = append(requirements, observation.Requirement)
		manualRuntimeRequired = manualRuntimeRequired || observation.ManualOperatorRuntimeActionRequired
		activationRequired = activationRequired || observation.CandidateActivationRequired
		gameOrMO2ReadRequired = gameOrMO2ReadRequired || observation.GameOrMO2ReadRequired
		filesystemMutationRequired = filesystemMutationRequired || observation.FilesystemMutationRequired
		networkRequired = networkRequired || observation.NetworkRequired
	}
	sort.Strings(requirements)
	if len(requirements) == 0 || len(requirements) != captureBundle.BlockedObservationCount {
		return RuntimeEvidenceManualGateRequest{}, fmt.Errorf("blocked observation scope is incomplete")
	}
	if !manualRuntimeRequired || !activationRequired {
		return RuntimeEvidenceManualGateRequest{}, fmt.Errorf("minimum local runtime scope is unexpectedly empty")
	}
	if networkRequired {
		return RuntimeEvidenceManualGateRequest{}, fmt.Errorf("required evidence unexpectedly needs network access")
	}

	gateRequest := RuntimeEvidenceManualGateRequest{
		SchemaVersion:                         RuntimeEvidenceManualGateRequestSchemaVersion,
		RuntimeEvidenceHandoffSHA256:          handoff.HandoffSHA256,
		CollectorProvenanceSHA256:             provenance.ProvenanceSHA256,
		CollectorAdmissionSHA256:              collectorAdmission.AdmissionSHA256,
		CaptureRequestSHA256:                  request.RequestSHA256,
		AuthorizationSHA256:                   authorization.AuthorizationSHA256,
		AuthorizationAdmissionSHA256:          authorizationAdmission.AdmissionSHA256,
		ManualFeasibilityBundleSHA256:         feasibility.BundleSHA256,
		ManualCaptureBundleSHA256:             captureBundle.BundleSHA256,
		ObservationRequirements:               requirements,
		BlockedObservationCount:               captureBundle.BlockedObservationCount,
		ManualOperatorRuntimeActionRequired:   manualRuntimeRequired,
		CandidateActivationRequired:           activationRequired,
		GameOrMO2ReadRequired:                 gameOrMO2ReadRequired,
		FilesystemMutationRequired:            filesystemMutationRequired,
		NetworkRequired:                       networkRequired,
		SeparateExplicitHumanAuthorizationReq: true,
		AuthorizationDecisionReady:            true,
		BlockedByStandingSafetyBoundary:       true,
		DevelopmentEvidenceOnly:               true,
		ProposalOnly:                          true,
	}
	gateRequest.RequestSHA256 = runtimeEvidenceManualGateRequestIdentity(gateRequest)
	return gateRequest, nil
}

func runtimeEvidenceManualGateRequestIdentity(request RuntimeEvidenceManualGateRequest) string {
	copyRequest := request
	copyRequest.RequestSHA256 = ""
	copyRequest.ObservationRequirements = append([]string(nil), request.ObservationRequirements...)
	sort.Strings(copyRequest.ObservationRequirements)
	encoded, err := json.Marshal(copyRequest)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
