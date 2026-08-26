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
	RuntimeEvidenceCaptureAuthorizationEvidenceSchemaVersion        = "modops.event142-runtime-evidence-capture-authorization-evidence.v1"
	RuntimeEvidenceCaptureAuthorizationAdmissionSchemaVersion       = "modops.event142-runtime-evidence-capture-authorization-admission.v1"
	RuntimeEvidenceCaptureAuthorizationScopeReadOnlyObserver        = "read_only_runtime_observation"
	maxRuntimeEvidenceCaptureAuthorizationTTLSeconds          int64 = 4 * 60 * 60
)

type RuntimeEvidenceCaptureAuthorizationEvidence struct {
	SchemaVersion                        string   `json:"schema_version"`
	CaptureRequestSHA256                 string   `json:"capture_request_sha256"`
	RuntimeEvidenceHandoffSHA256         string   `json:"runtime_evidence_handoff_sha256"`
	CollectorProvenanceSHA256            string   `json:"collector_provenance_sha256"`
	CollectorAdmissionSHA256             string   `json:"collector_admission_sha256"`
	AuthorizationID                      string   `json:"authorization_id"`
	Platform                             string   `json:"platform"`
	CollectionMode                       string   `json:"collection_mode"`
	Scope                                string   `json:"scope"`
	ObservationRequirements              []string `json:"observation_requirements"`
	AuthorizedUnix                       int64    `json:"authorized_unix"`
	ExpiresUnix                          int64    `json:"expires_unix"`
	LocalAuthorizationEvidenceSHA256     string   `json:"local_authorization_evidence_sha256"`
	AuthorizationGranted                 bool     `json:"authorization_granted"`
	ReadOnlyCollectorExecutionApproved   bool     `json:"read_only_collector_execution_approved"`
	LocalRuntimeObservationApproved      bool     `json:"local_runtime_observation_approved"`
	GameOrMO2ReadApproved                bool     `json:"game_or_mo2_read_approved"`
	FilesystemWriteApproved              bool     `json:"filesystem_write_approved"`
	ProviderCallsApproved                bool     `json:"provider_calls_approved"`
	NetworkCallsApproved                 bool     `json:"network_calls_approved"`
	ProcessTerminationApproved           bool     `json:"process_termination_approved"`
	RuntimeActionApproved                bool     `json:"runtime_action_approved"`
	FormalProfileWriteApproved           bool     `json:"formal_profile_write_approved"`
	ModActivationApproved                bool     `json:"mod_activation_approved"`
	LOOTExecutionApproved                bool     `json:"loot_execution_approved"`
	LoadOrderApplyApproved               bool     `json:"load_order_apply_approved"`
	AutomaticReplacementApproved         bool     `json:"automatic_replacement_approved"`
	AutomaticDeletionApproved            bool     `json:"automatic_deletion_approved"`
	RuntimeSupervisorIntegrationApproved bool     `json:"runtime_supervisor_integration_approved"`
	CloudAutomaticInvocationApproved     bool     `json:"cloud_automatic_invocation_approved"`
	AuthorizationSHA256                  string   `json:"authorization_sha256"`
}

type RuntimeEvidenceCaptureAuthorizationAdmission struct {
	SchemaVersion                          string `json:"schema_version"`
	CaptureRequestSHA256                   string `json:"capture_request_sha256"`
	RuntimeEvidenceHandoffSHA256           string `json:"runtime_evidence_handoff_sha256"`
	CollectorProvenanceSHA256              string `json:"collector_provenance_sha256"`
	CollectorAdmissionSHA256               string `json:"collector_admission_sha256"`
	AuthorizationEvidenceSHA256            string `json:"authorization_evidence_sha256"`
	AuthorizationSHA256                    string `json:"authorization_sha256"`
	ExactUpstreamReconstructionVerified    bool   `json:"exact_upstream_reconstruction_verified"`
	AuthorizationEvidenceStructurallyValid bool   `json:"authorization_evidence_structurally_valid"`
	ObservationScopeExact                  bool   `json:"observation_scope_exact"`
	TimeWindowValid                        bool   `json:"time_window_valid"`
	ReadOnlyCollectorScopeVerified         bool   `json:"read_only_collector_scope_verified"`
	SeparateLocalExecutionGateRequired     bool   `json:"separate_local_execution_gate_required"`
	CaptureAuthorized                      bool   `json:"capture_authorized"`
	CollectorExecutionAuthorized           bool   `json:"collector_execution_authorized"`
	LocalRuntimeObservationAuthorized      bool   `json:"local_runtime_observation_authorized"`
	GameOrMO2ReadAuthorized                bool   `json:"game_or_mo2_read_authorized"`
	FilesystemWriteAuthorized              bool   `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                bool   `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                 bool   `json:"network_calls_authorized"`
	ProcessTerminationAuthorized           bool   `json:"process_termination_authorized"`
	RuntimeActionAuthorized                bool   `json:"runtime_action_authorized"`
	FormalProfileWriteAuthorized           bool   `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                bool   `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool   `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool   `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool   `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool   `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocationAuthorized     bool   `json:"cloud_automatic_invocation_authorized"`
	RealRuntimeQualificationEstablished    bool   `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed             bool   `json:"real_runtime_capacity_claimed"`
	ProposalOnly                           bool   `json:"proposal_only"`
	ProductionScopeIncluded                bool   `json:"production_scope_included"`
	AdmissionSHA256                        string `json:"admission_sha256"`
}

// AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence performs structural,
// execution-neutral admission of future local authorization evidence. It
// reconstructs the exact capture request and verifies a short-lived read-only
// observation scope, but it does not execute the collector or authorize capture,
// local runtime observation, Game/MO2 access, filesystem mutation, provider or
// network access, runtime actions, production behavior, or runtime qualification.
func AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(
	handoff RuntimeEvidenceHandoff,
	provenance RuntimeEvidenceCollectorProvenance,
	collectorAdmission RuntimeEvidenceCollectorContractAdmission,
	request RuntimeEvidenceCaptureRequest,
	authorization RuntimeEvidenceCaptureAuthorizationEvidence,
) (RuntimeEvidenceCaptureAuthorizationAdmission, error) {
	expectedRequest, err := BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, collectorAdmission)
	if err != nil {
		return RuntimeEvidenceCaptureAuthorizationAdmission{}, fmt.Errorf("capture request reconstruction: %w", err)
	}
	if !reflect.DeepEqual(request, expectedRequest) {
		return RuntimeEvidenceCaptureAuthorizationAdmission{}, fmt.Errorf("capture request does not match exact validated reconstruction")
	}
	if err := validateRuntimeEvidenceCaptureAuthorizationEvidence(authorization, request, handoff); err != nil {
		return RuntimeEvidenceCaptureAuthorizationAdmission{}, fmt.Errorf("capture authorization evidence: %w", err)
	}

	admission := RuntimeEvidenceCaptureAuthorizationAdmission{
		SchemaVersion:                          RuntimeEvidenceCaptureAuthorizationAdmissionSchemaVersion,
		CaptureRequestSHA256:                   request.RequestSHA256,
		RuntimeEvidenceHandoffSHA256:           handoff.HandoffSHA256,
		CollectorProvenanceSHA256:              provenance.ProvenanceSHA256,
		CollectorAdmissionSHA256:               collectorAdmission.AdmissionSHA256,
		AuthorizationEvidenceSHA256:            authorization.LocalAuthorizationEvidenceSHA256,
		AuthorizationSHA256:                    authorization.AuthorizationSHA256,
		ExactUpstreamReconstructionVerified:    true,
		AuthorizationEvidenceStructurallyValid: true,
		ObservationScopeExact:                  true,
		TimeWindowValid:                        true,
		ReadOnlyCollectorScopeVerified:         true,
		SeparateLocalExecutionGateRequired:     true,
		ProposalOnly:                           true,
	}
	admission.AdmissionSHA256 = runtimeEvidenceCaptureAuthorizationAdmissionIdentity(admission)
	return admission, nil
}

func validateRuntimeEvidenceCaptureAuthorizationEvidence(authorization RuntimeEvidenceCaptureAuthorizationEvidence, request RuntimeEvidenceCaptureRequest, handoff RuntimeEvidenceHandoff) error {
	if authorization.SchemaVersion != RuntimeEvidenceCaptureAuthorizationEvidenceSchemaVersion {
		return fmt.Errorf("unexpected schema %q", authorization.SchemaVersion)
	}
	if authorization.CaptureRequestSHA256 != request.RequestSHA256 || authorization.RuntimeEvidenceHandoffSHA256 != request.RuntimeEvidenceHandoffSHA256 || authorization.CollectorProvenanceSHA256 != request.CollectorProvenanceSHA256 || authorization.CollectorAdmissionSHA256 != request.CollectorAdmissionSHA256 {
		return fmt.Errorf("authorization upstream binding drift")
	}
	if !validOpaqueCanaryID(authorization.AuthorizationID) {
		return fmt.Errorf("authorization_id is invalid")
	}
	if authorization.Platform != request.Platform || authorization.CollectionMode != request.CollectionMode {
		return fmt.Errorf("authorization platform or collection-mode drift")
	}
	if authorization.Scope != RuntimeEvidenceCaptureAuthorizationScopeReadOnlyObserver {
		return fmt.Errorf("unsupported authorization scope %q", authorization.Scope)
	}
	if err := validateRuntimeEvidenceCaptureAuthorizationObservationScope(authorization.ObservationRequirements, request.ObservationRequirements); err != nil {
		return err
	}
	if authorization.AuthorizedUnix < handoff.EvaluationUnix || authorization.AuthorizedUnix <= 0 || authorization.ExpiresUnix <= authorization.AuthorizedUnix {
		return fmt.Errorf("authorization time window is invalid")
	}
	if authorization.ExpiresUnix-authorization.AuthorizedUnix > maxRuntimeEvidenceCaptureAuthorizationTTLSeconds {
		return fmt.Errorf("authorization TTL exceeds bounded maximum")
	}
	if !validUpperSHA256(authorization.LocalAuthorizationEvidenceSHA256) {
		return fmt.Errorf("local authorization evidence identity is invalid")
	}
	if !authorization.AuthorizationGranted || !authorization.ReadOnlyCollectorExecutionApproved || !authorization.LocalRuntimeObservationApproved {
		return fmt.Errorf("read-only local capture authorization is incomplete")
	}
	if authorization.GameOrMO2ReadApproved || authorization.FilesystemWriteApproved || authorization.ProviderCallsApproved || authorization.NetworkCallsApproved || authorization.ProcessTerminationApproved || authorization.RuntimeActionApproved || authorization.FormalProfileWriteApproved || authorization.ModActivationApproved || authorization.LOOTExecutionApproved || authorization.LoadOrderApplyApproved || authorization.AutomaticReplacementApproved || authorization.AutomaticDeletionApproved || authorization.RuntimeSupervisorIntegrationApproved || authorization.CloudAutomaticInvocationApproved {
		return fmt.Errorf("authorization evidence opens an unauthorized runtime, filesystem, provider, network, or production capability")
	}
	if !validUpperSHA256(authorization.AuthorizationSHA256) || authorization.AuthorizationSHA256 != runtimeEvidenceCaptureAuthorizationIdentity(authorization) {
		return fmt.Errorf("authorization_sha256 identity drift")
	}
	return nil
}

func validateRuntimeEvidenceCaptureAuthorizationObservationScope(actual, expected []string) error {
	if len(actual) == 0 || len(actual) != len(expected) {
		return fmt.Errorf("authorization observation scope mismatch")
	}
	actualCopy := append([]string(nil), actual...)
	expectedCopy := append([]string(nil), expected...)
	sort.Strings(actualCopy)
	sort.Strings(expectedCopy)
	for index := range actualCopy {
		if actualCopy[index] != expectedCopy[index] {
			return fmt.Errorf("authorization observation scope mismatch")
		}
		if index > 0 && actualCopy[index] == actualCopy[index-1] {
			return fmt.Errorf("authorization observation scope contains duplicates")
		}
	}
	return nil
}

func runtimeEvidenceCaptureAuthorizationIdentity(authorization RuntimeEvidenceCaptureAuthorizationEvidence) string {
	copyAuthorization := authorization
	copyAuthorization.AuthorizationSHA256 = ""
	copyAuthorization.ObservationRequirements = append([]string(nil), authorization.ObservationRequirements...)
	sort.Strings(copyAuthorization.ObservationRequirements)
	encoded, err := json.Marshal(copyAuthorization)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func runtimeEvidenceCaptureAuthorizationAdmissionIdentity(admission RuntimeEvidenceCaptureAuthorizationAdmission) string {
	copyAdmission := admission
	copyAdmission.AdmissionSHA256 = ""
	encoded, err := json.Marshal(copyAdmission)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
