package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
)

const RuntimeEvidenceCaptureRequestSchemaVersion = "modops.event142-runtime-evidence-capture-request.v1"

type RuntimeEvidenceCaptureRequest struct {
	SchemaVersion                              string   `json:"schema_version"`
	RuntimeEvidenceHandoffSHA256               string   `json:"runtime_evidence_handoff_sha256"`
	CollectorProvenanceSHA256                  string   `json:"collector_provenance_sha256"`
	CollectorAdmissionSHA256                   string   `json:"collector_admission_sha256"`
	CaptureRequestID                           string   `json:"capture_request_id"`
	Platform                                   string   `json:"platform"`
	CollectionMode                             string   `json:"collection_mode"`
	ObservationRequirements                    []string `json:"observation_requirements"`
	LocalWindowsEvidenceRequired               bool     `json:"local_windows_evidence_required"`
	SeparateLocalAuthorizationEvidenceRequired bool     `json:"separate_local_authorization_evidence_required"`
	CollectorExecutionAuthorized               bool     `json:"collector_execution_authorized"`
	LocalRuntimeObservationAuthorized          bool     `json:"local_runtime_observation_authorized"`
	GameOrMO2ReadAuthorized                    bool     `json:"game_or_mo2_read_authorized"`
	FilesystemWriteAuthorized                  bool     `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                    bool     `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                     bool     `json:"network_calls_authorized"`
	ProcessTerminationAuthorized               bool     `json:"process_termination_authorized"`
	RuntimeActionAuthorized                    bool     `json:"runtime_action_authorized"`
	FormalProfileWriteAuthorized               bool     `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                    bool     `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                    bool     `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized                   bool     `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized             bool     `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized                bool     `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized     bool     `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocationAuthorized         bool     `json:"cloud_automatic_invocation_authorized"`
	RealRuntimeQualificationEstablished        bool     `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed                  bool     `json:"real_runtime_capacity_claimed"`
	ProposalOnly                               bool     `json:"proposal_only"`
	ProductionScopeIncluded                    bool     `json:"production_scope_included"`
	RequestSHA256                              string   `json:"request_sha256"`
}

// BuildEvent142RuntimeEvidenceCaptureRequest creates a deterministic handoff for
// a future, separately authorized local Windows evidence capture. It validates
// the previously admitted collector provenance and preserves all runtime,
// filesystem, provider, network, production, and supervisor authorities as
// closed. The returned request is planning metadata only and cannot execute a
// collector or establish real-runtime qualification or capacity.
func BuildEvent142RuntimeEvidenceCaptureRequest(handoff RuntimeEvidenceHandoff, provenance RuntimeEvidenceCollectorProvenance, admission RuntimeEvidenceCollectorContractAdmission) (RuntimeEvidenceCaptureRequest, error) {
	expectedAdmission, err := AdmitEvent142RuntimeEvidenceCollectorContract(handoff, provenance)
	if err != nil {
		return RuntimeEvidenceCaptureRequest{}, fmt.Errorf("collector contract: %w", err)
	}
	if admission != expectedAdmission {
		return RuntimeEvidenceCaptureRequest{}, fmt.Errorf("collector admission does not match exact validated reconstruction")
	}
	if !admission.ProposalOnly || !admission.FutureLocalWindowsCaptureRequired || !admission.CaptureAuthorizationRequired || admission.CaptureAuthorized || admission.RealRuntimeQualificationEstablished || admission.RealRuntimeCapacityClaimed || admission.ProductionScopeIncluded {
		return RuntimeEvidenceCaptureRequest{}, fmt.Errorf("collector admission safety boundary drift")
	}

	requirements := append([]string(nil), provenance.ObservationRequirements...)
	sort.Strings(requirements)
	request := RuntimeEvidenceCaptureRequest{
		SchemaVersion:                              RuntimeEvidenceCaptureRequestSchemaVersion,
		RuntimeEvidenceHandoffSHA256:               handoff.HandoffSHA256,
		CollectorProvenanceSHA256:                  provenance.ProvenanceSHA256,
		CollectorAdmissionSHA256:                   admission.AdmissionSHA256,
		CaptureRequestID:                           "capture_request_" + strings.ToLower(admission.AdmissionSHA256[:16]),
		Platform:                                   provenance.Platform,
		CollectionMode:                             provenance.CollectionMode,
		ObservationRequirements:                    requirements,
		LocalWindowsEvidenceRequired:               true,
		SeparateLocalAuthorizationEvidenceRequired: true,
		ProposalOnly:                               true,
	}
	if !validOpaqueCanaryID(request.CaptureRequestID) {
		return RuntimeEvidenceCaptureRequest{}, fmt.Errorf("derived capture_request_id is invalid")
	}
	request.RequestSHA256 = runtimeEvidenceCaptureRequestIdentity(request)
	return request, nil
}

func runtimeEvidenceCaptureRequestIdentity(request RuntimeEvidenceCaptureRequest) string {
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
