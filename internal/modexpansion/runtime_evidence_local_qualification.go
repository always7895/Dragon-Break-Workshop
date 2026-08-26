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
	RuntimeEvidenceLocalExecutionAttestationSchemaVersion = "modops.event142-local-runtime-evidence-execution-attestation.v1"
	RuntimeEvidenceLocalQualificationSchemaVersion        = "modops.event142-local-runtime-evidence-qualification.v1"
	RuntimeEvidenceLocalExecutionModeManualWindows        = "manual_local_windows_bounded_capture"
)

type RuntimeEvidenceLocalExecutionAttestation struct {
	SchemaVersion                         string   `json:"schema_version"`
	CaptureRequestSHA256                  string   `json:"capture_request_sha256"`
	AuthorizationSHA256                   string   `json:"authorization_sha256"`
	AuthorizationAdmissionSHA256          string   `json:"authorization_admission_sha256"`
	CollectorProvenanceSHA256             string   `json:"collector_provenance_sha256"`
	CollectorAdmissionSHA256              string   `json:"collector_admission_sha256"`
	CollectorBinarySHA256                 string   `json:"collector_binary_sha256"`
	RuntimeEvidencePacketSHA256           string   `json:"runtime_evidence_packet_sha256"`
	ExecutionID                           string   `json:"execution_id"`
	ExecutionMode                         string   `json:"execution_mode"`
	ObservationRequirements               []string `json:"observation_requirements"`
	StartedUnix                           int64    `json:"started_unix"`
	CompletedUnix                         int64    `json:"completed_unix"`
	ManualLocalInvocation                 bool     `json:"manual_local_invocation"`
	CloudAutomaticInvocation              bool     `json:"cloud_automatic_invocation"`
	SyntheticValidationFixture            bool     `json:"synthetic_validation_fixture"`
	CollectorExitCode                     int      `json:"collector_exit_code"`
	LocalWindowsExecutionObserved         bool     `json:"local_windows_execution_observed"`
	ExecutionEvidenceTrusted              bool     `json:"execution_evidence_trusted"`
	ExecutionEvidenceComplete             bool     `json:"execution_evidence_complete"`
	IndependentLocalReviewCompleted       bool     `json:"independent_local_review_completed"`
	GameOrMO2ReadPerformed                bool     `json:"game_or_mo2_read_performed"`
	FilesystemMutationPerformed           bool     `json:"filesystem_mutation_performed"`
	ProviderCallsMade                     bool     `json:"provider_calls_made"`
	NetworkCallsMade                      bool     `json:"network_calls_made"`
	ProcessTerminationPerformed           bool     `json:"process_termination_performed"`
	RuntimeActionPerformed                bool     `json:"runtime_action_performed"`
	FormalProfileWritePerformed           bool     `json:"formal_profile_write_performed"`
	ModActivationPerformed                bool     `json:"mod_activation_performed"`
	LOOTExecutionPerformed                bool     `json:"loot_execution_performed"`
	LoadOrderApplyPerformed               bool     `json:"load_order_apply_performed"`
	AutomaticReplacementPerformed         bool     `json:"automatic_replacement_performed"`
	AutomaticDeletionPerformed            bool     `json:"automatic_deletion_performed"`
	RuntimeSupervisorIntegrationPerformed bool     `json:"runtime_supervisor_integration_performed"`
	ExecutionEvidenceSHA256               string   `json:"execution_evidence_sha256"`
	AttestationSHA256                     string   `json:"attestation_sha256"`
}

type RuntimeEvidenceLocalQualification struct {
	SchemaVersion                          string `json:"schema_version"`
	RuntimeEvidenceHandoffSHA256           string `json:"runtime_evidence_handoff_sha256"`
	CollectorProvenanceSHA256              string `json:"collector_provenance_sha256"`
	CollectorAdmissionSHA256               string `json:"collector_admission_sha256"`
	CaptureRequestSHA256                   string `json:"capture_request_sha256"`
	AuthorizationSHA256                    string `json:"authorization_sha256"`
	AuthorizationAdmissionSHA256           string `json:"authorization_admission_sha256"`
	RuntimeEvidencePacketSHA256            string `json:"runtime_evidence_packet_sha256"`
	PacketAdmissionSHA256                  string `json:"packet_admission_sha256"`
	LocalExecutionAttestationSHA256        string `json:"local_execution_attestation_sha256"`
	ExactUpstreamReconstructionVerified    bool   `json:"exact_upstream_reconstruction_verified"`
	CollectorBinaryBindingVerified         bool   `json:"collector_binary_binding_verified"`
	AuthorizationVerified                  bool   `json:"authorization_verified"`
	LocalExecutionAttestationVerified      bool   `json:"local_execution_attestation_verified"`
	ObservationScopeExact                  bool   `json:"observation_scope_exact"`
	LocalRuntimeCaptureVerified            bool   `json:"local_runtime_capture_verified"`
	CollectorAuthorizationVerified         bool   `json:"collector_authorization_verified"`
	AllObservationsPass                    bool   `json:"all_observations_pass"`
	RealRuntimeQualificationEstablished    bool   `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed             bool   `json:"real_runtime_capacity_claimed"`
	DevelopmentEvidenceOnly                bool   `json:"development_evidence_only"`
	RuntimeActionAuthorized                bool   `json:"runtime_action_authorized"`
	FilesystemWriteAuthorized              bool   `json:"filesystem_write_authorized"`
	FormalProfileWriteAuthorized           bool   `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                bool   `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool   `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool   `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool   `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool   `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocationAuthorized     bool   `json:"cloud_automatic_invocation_authorized"`
	ProductionScopeIncluded                bool   `json:"production_scope_included"`
	QualificationSHA256                    string `json:"qualification_sha256"`
}

// QualifyEvent142LocalRuntimeEvidence performs an offline, exact-binding
// qualification of a locally produced runtime-evidence packet. It revalidates
// the complete handoff, collector, request, and authorization chain and requires
// an independently reviewed, non-synthetic, manual local execution attestation.
// This function performs no collection or runtime action and grants no runtime,
// filesystem-write, MOD activation, LOOT, load-order, supervisor, cloud, or
// production authority.
func QualifyEvent142LocalRuntimeEvidence(
	handoff RuntimeEvidenceHandoff,
	provenance RuntimeEvidenceCollectorProvenance,
	collectorAdmission RuntimeEvidenceCollectorContractAdmission,
	request RuntimeEvidenceCaptureRequest,
	authorization RuntimeEvidenceCaptureAuthorizationEvidence,
	authorizationAdmission RuntimeEvidenceCaptureAuthorizationAdmission,
	packet FutureRuntimeEvidencePacket,
	execution RuntimeEvidenceLocalExecutionAttestation,
) (RuntimeEvidenceLocalQualification, error) {
	expectedRequest, err := BuildEvent142RuntimeEvidenceCaptureRequest(handoff, provenance, collectorAdmission)
	if err != nil {
		return RuntimeEvidenceLocalQualification{}, fmt.Errorf("capture request reconstruction: %w", err)
	}
	if !reflect.DeepEqual(request, expectedRequest) {
		return RuntimeEvidenceLocalQualification{}, fmt.Errorf("capture request does not match exact validated reconstruction")
	}
	expectedAuthorizationAdmission, err := AdmitEvent142RuntimeEvidenceCaptureAuthorizationEvidence(handoff, provenance, collectorAdmission, request, authorization)
	if err != nil {
		return RuntimeEvidenceLocalQualification{}, fmt.Errorf("capture authorization reconstruction: %w", err)
	}
	if !reflect.DeepEqual(authorizationAdmission, expectedAuthorizationAdmission) {
		return RuntimeEvidenceLocalQualification{}, fmt.Errorf("capture authorization admission does not match exact validated reconstruction")
	}
	packetAdmission, err := AdmitEvent142FutureRuntimeEvidencePacket(handoff, packet)
	if err != nil {
		return RuntimeEvidenceLocalQualification{}, fmt.Errorf("runtime evidence packet admission: %w", err)
	}
	if packet.CollectionKind != RuntimeEvidenceCollectionLocalWindows || !packetAdmission.LocalRuntimeCaptureDeclared {
		return RuntimeEvidenceLocalQualification{}, fmt.Errorf("runtime evidence packet is not a bounded local Windows capture")
	}
	if packet.CollectorEvidenceSHA256 != provenance.CollectorBinarySHA256 {
		return RuntimeEvidenceLocalQualification{}, fmt.Errorf("runtime evidence packet collector binding drift")
	}
	if err := validateRuntimeEvidenceLocalExecutionAttestation(execution, provenance, collectorAdmission, request, authorization, authorizationAdmission, packet); err != nil {
		return RuntimeEvidenceLocalQualification{}, fmt.Errorf("local execution attestation: %w", err)
	}

	qualification := RuntimeEvidenceLocalQualification{
		SchemaVersion:                       RuntimeEvidenceLocalQualificationSchemaVersion,
		RuntimeEvidenceHandoffSHA256:        handoff.HandoffSHA256,
		CollectorProvenanceSHA256:           provenance.ProvenanceSHA256,
		CollectorAdmissionSHA256:            collectorAdmission.AdmissionSHA256,
		CaptureRequestSHA256:                request.RequestSHA256,
		AuthorizationSHA256:                 authorization.AuthorizationSHA256,
		AuthorizationAdmissionSHA256:        authorizationAdmission.AdmissionSHA256,
		RuntimeEvidencePacketSHA256:         packet.PacketSHA256,
		PacketAdmissionSHA256:               packetAdmission.AdmissionSHA256,
		LocalExecutionAttestationSHA256:     execution.AttestationSHA256,
		ExactUpstreamReconstructionVerified: true,
		CollectorBinaryBindingVerified:      true,
		AuthorizationVerified:               true,
		LocalExecutionAttestationVerified:   true,
		ObservationScopeExact:               true,
		LocalRuntimeCaptureVerified:         true,
		CollectorAuthorizationVerified:      true,
		AllObservationsPass:                 packetAdmission.AllObservationsPass,
		RealRuntimeQualificationEstablished: packetAdmission.AllObservationsPass,
		DevelopmentEvidenceOnly:             true,
	}
	qualification.QualificationSHA256 = runtimeEvidenceLocalQualificationIdentity(qualification)
	return qualification, nil
}

func validateRuntimeEvidenceLocalExecutionAttestation(
	execution RuntimeEvidenceLocalExecutionAttestation,
	provenance RuntimeEvidenceCollectorProvenance,
	collectorAdmission RuntimeEvidenceCollectorContractAdmission,
	request RuntimeEvidenceCaptureRequest,
	authorization RuntimeEvidenceCaptureAuthorizationEvidence,
	authorizationAdmission RuntimeEvidenceCaptureAuthorizationAdmission,
	packet FutureRuntimeEvidencePacket,
) error {
	if execution.SchemaVersion != RuntimeEvidenceLocalExecutionAttestationSchemaVersion {
		return fmt.Errorf("unexpected schema %q", execution.SchemaVersion)
	}
	if execution.CaptureRequestSHA256 != request.RequestSHA256 || execution.AuthorizationSHA256 != authorization.AuthorizationSHA256 || execution.AuthorizationAdmissionSHA256 != authorizationAdmission.AdmissionSHA256 || execution.CollectorProvenanceSHA256 != provenance.ProvenanceSHA256 || execution.CollectorAdmissionSHA256 != collectorAdmission.AdmissionSHA256 || execution.CollectorBinarySHA256 != provenance.CollectorBinarySHA256 || execution.RuntimeEvidencePacketSHA256 != packet.PacketSHA256 {
		return fmt.Errorf("execution attestation upstream binding drift")
	}
	if !validOpaqueCanaryID(execution.ExecutionID) {
		return fmt.Errorf("execution_id is invalid")
	}
	if execution.ExecutionMode != RuntimeEvidenceLocalExecutionModeManualWindows {
		return fmt.Errorf("unsupported execution_mode %q", execution.ExecutionMode)
	}
	if err := validateRuntimeEvidenceCaptureAuthorizationObservationScope(execution.ObservationRequirements, request.ObservationRequirements); err != nil {
		return fmt.Errorf("execution observation scope: %w", err)
	}
	if execution.StartedUnix < authorization.AuthorizedUnix || execution.StartedUnix <= 0 || execution.CompletedUnix < execution.StartedUnix || execution.CompletedUnix > authorization.ExpiresUnix || packet.EvaluationUnix < execution.CompletedUnix {
		return fmt.Errorf("execution time window is outside the admitted authorization or packet evaluation")
	}
	if !execution.ManualLocalInvocation || execution.CloudAutomaticInvocation {
		return fmt.Errorf("execution must be manual local invocation with cloud automatic invocation disabled")
	}
	if execution.SyntheticValidationFixture {
		return fmt.Errorf("synthetic validation fixture cannot establish local runtime qualification")
	}
	if execution.CollectorExitCode != 0 || !execution.LocalWindowsExecutionObserved || !execution.ExecutionEvidenceTrusted || !execution.ExecutionEvidenceComplete || !execution.IndependentLocalReviewCompleted {
		return fmt.Errorf("local execution evidence is incomplete, untrusted, or unsuccessful")
	}
	if execution.GameOrMO2ReadPerformed || execution.FilesystemMutationPerformed || execution.ProviderCallsMade || execution.NetworkCallsMade || execution.ProcessTerminationPerformed || execution.RuntimeActionPerformed || execution.FormalProfileWritePerformed || execution.ModActivationPerformed || execution.LOOTExecutionPerformed || execution.LoadOrderApplyPerformed || execution.AutomaticReplacementPerformed || execution.AutomaticDeletionPerformed || execution.RuntimeSupervisorIntegrationPerformed {
		return fmt.Errorf("local execution attestation records a forbidden collector or production action")
	}
	if !validUpperSHA256(execution.ExecutionEvidenceSHA256) {
		return fmt.Errorf("execution evidence identity is invalid")
	}
	if !validUpperSHA256(execution.AttestationSHA256) || execution.AttestationSHA256 != runtimeEvidenceLocalExecutionAttestationIdentity(execution) {
		return fmt.Errorf("attestation_sha256 identity drift")
	}
	return nil
}

func runtimeEvidenceLocalExecutionAttestationIdentity(execution RuntimeEvidenceLocalExecutionAttestation) string {
	copyExecution := execution
	copyExecution.AttestationSHA256 = ""
	copyExecution.ObservationRequirements = append([]string(nil), execution.ObservationRequirements...)
	sort.Strings(copyExecution.ObservationRequirements)
	encoded, err := json.Marshal(copyExecution)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func runtimeEvidenceLocalQualificationIdentity(qualification RuntimeEvidenceLocalQualification) string {
	copyQualification := qualification
	copyQualification.QualificationSHA256 = ""
	encoded, err := json.Marshal(copyQualification)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
