package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"
	"sort"
	"strings"
)

const (
	RuntimeEvidencePacketAdmissionSchemaVersion = "modops.event142-runtime-evidence-packet-admission.v1"

	RuntimeEvidenceCollectionSyntheticFixture = "synthetic_validation_fixture"
	RuntimeEvidenceCollectionLocalWindows     = "local_windows_bounded_capture"

	RuntimeEvidenceObservationPass        = "pass"
	RuntimeEvidenceObservationFail        = "fail"
	RuntimeEvidenceObservationUnavailable = "unavailable"

	maxRuntimeEvidenceObservationBytes int64 = 1 << 30
)

type RuntimeEvidenceObservation struct {
	Requirement    string `json:"requirement"`
	Status         string `json:"status"`
	EvidenceSHA256 string `json:"evidence_sha256"`
	EvidenceBytes  int64  `json:"evidence_bytes"`
	ObservedUnix   int64  `json:"observed_unix"`
	TTLSeconds     int64  `json:"ttl_seconds"`
	Trusted        bool   `json:"trusted"`
	Complete       bool   `json:"complete"`
}

type RuntimeEvidenceCandidatePacket struct {
	CandidateID             string                       `json:"candidate_id"`
	CandidateIdentitySHA256 string                       `json:"candidate_identity_sha256"`
	CanaryReviewSHA256      string                       `json:"canary_review_sha256"`
	Observations            []RuntimeEvidenceObservation `json:"observations"`
}

type FutureRuntimeEvidencePacket struct {
	SchemaVersion                string                           `json:"schema_version"`
	RuntimeEvidenceHandoffSHA256 string                           `json:"runtime_evidence_handoff_sha256"`
	EvaluationUnix               int64                            `json:"evaluation_unix"`
	CollectionKind               string                           `json:"collection_kind"`
	CollectorEvidenceSHA256      string                           `json:"collector_evidence_sha256"`
	Candidates                   []RuntimeEvidenceCandidatePacket `json:"candidates"`
	PacketSHA256                 string                           `json:"packet_sha256"`
}

type RuntimeEvidencePacketAdmission struct {
	SchemaVersion                          string `json:"schema_version"`
	RuntimeEvidenceHandoffSHA256           string `json:"runtime_evidence_handoff_sha256"`
	RuntimeEvidencePacketSHA256            string `json:"runtime_evidence_packet_sha256"`
	EvaluationUnix                         int64  `json:"evaluation_unix"`
	CollectionKind                         string `json:"collection_kind"`
	CandidateCoverageComplete              bool   `json:"candidate_coverage_complete"`
	ObservationCoverageComplete            bool   `json:"observation_coverage_complete"`
	EvidenceMetadataComplete               bool   `json:"evidence_metadata_complete"`
	EvidenceFresh                          bool   `json:"evidence_fresh"`
	EvidenceTrusted                        bool   `json:"evidence_trusted"`
	AllObservationsPass                    bool   `json:"all_observations_pass"`
	LocalRuntimeCaptureDeclared            bool   `json:"local_runtime_capture_declared"`
	LocalRuntimeCaptureVerified            bool   `json:"local_runtime_capture_verified"`
	CollectorAuthorizationVerified         bool   `json:"collector_authorization_verified"`
	RealRuntimeQualificationEstablished    bool   `json:"real_runtime_qualification_established"`
	SyntheticCapacityQualificationClaimed  bool   `json:"synthetic_capacity_qualification_claimed"`
	ProposalOnly                           bool   `json:"proposal_only"`
	RuntimeActionAuthorized                bool   `json:"runtime_action_authorized"`
	FilesystemWriteAuthorized              bool   `json:"filesystem_write_authorized"`
	FormalProfileWriteAuthorized           bool   `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                bool   `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool   `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool   `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool   `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool   `json:"runtime_supervisor_integration_authorized"`
	ProductionScopeIncluded                bool   `json:"production_scope_included"`
	AdmissionSHA256                        string `json:"admission_sha256"`
}

// AdmitEvent142FutureRuntimeEvidencePacket performs offline structural admission
// of a future runtime-evidence packet against an exact Event142 handoff. It does
// not collect evidence, verify collector authorization, establish runtime
// qualification, touch Game/MO2 state, mutate the filesystem, call providers or
// the network, or authorize execution.
func AdmitEvent142FutureRuntimeEvidencePacket(handoff RuntimeEvidenceHandoff, packet FutureRuntimeEvidencePacket) (RuntimeEvidencePacketAdmission, error) {
	if err := validateRuntimeEvidenceHandoffForPacketAdmission(handoff); err != nil {
		return RuntimeEvidencePacketAdmission{}, fmt.Errorf("runtime evidence handoff: %w", err)
	}
	allPass, err := validateFutureRuntimeEvidencePacket(packet, handoff)
	if err != nil {
		return RuntimeEvidencePacketAdmission{}, fmt.Errorf("future runtime evidence packet: %w", err)
	}

	admission := RuntimeEvidencePacketAdmission{
		SchemaVersion:                       RuntimeEvidencePacketAdmissionSchemaVersion,
		RuntimeEvidenceHandoffSHA256:        handoff.HandoffSHA256,
		RuntimeEvidencePacketSHA256:         packet.PacketSHA256,
		EvaluationUnix:                      packet.EvaluationUnix,
		CollectionKind:                      packet.CollectionKind,
		CandidateCoverageComplete:           true,
		ObservationCoverageComplete:         true,
		EvidenceMetadataComplete:            true,
		EvidenceFresh:                       true,
		EvidenceTrusted:                     true,
		AllObservationsPass:                 allPass,
		LocalRuntimeCaptureDeclared:         packet.CollectionKind == RuntimeEvidenceCollectionLocalWindows,
		LocalRuntimeCaptureVerified:         false,
		CollectorAuthorizationVerified:      false,
		RealRuntimeQualificationEstablished: false,
		ProposalOnly:                        true,
	}
	admission.AdmissionSHA256 = runtimeEvidencePacketAdmissionIdentity(admission)
	return admission, nil
}

func validateRuntimeEvidenceHandoffForPacketAdmission(handoff RuntimeEvidenceHandoff) error {
	if handoff.SchemaVersion != RuntimeEvidenceHandoffSchemaVersion || handoff.ExpectedEvidencePacketSchemaVersion != FutureRuntimeEvidencePacketSchemaVersion {
		return fmt.Errorf("unexpected schema")
	}
	if !validUpperSHA256(handoff.HandoffSHA256) || handoff.HandoffSHA256 != runtimeEvidenceHandoffIdentity(handoff) {
		return fmt.Errorf("handoff_sha256 identity drift")
	}
	if handoff.EvaluationUnix <= 0 || !handoff.CandidateCoverageComplete || !handoff.ObservationCoverageComplete || !handoff.FutureLocalRuntimeEvidenceRequired {
		return fmt.Errorf("handoff coverage is incomplete")
	}
	if handoff.RuntimeEvidenceCollected || handoff.EvidenceCollectionAuthorized || !handoff.ProposalOnly || handoff.GameOrMO2ReadAuthorized || handoff.FilesystemWriteAuthorized || handoff.ProviderCallsAuthorized || handoff.NetworkCallsAuthorized || handoff.RuntimeActionAuthorized || handoff.FormalProfileWriteAuthorized || handoff.ModActivationAuthorized || handoff.LOOTExecutionAuthorized || handoff.LoadOrderApplyAuthorized || handoff.AutomaticReplacementAuthorized || handoff.AutomaticDeletionAuthorized || handoff.RuntimeSupervisorIntegrationAuthorized || handoff.ProductionScopeIncluded {
		return fmt.Errorf("handoff opens an unauthorized evidence-collection, runtime, or production boundary")
	}
	if len(handoff.Candidates) == 0 || len(handoff.Candidates) > ValidatedSinglePlanEnvelope {
		return fmt.Errorf("candidate count outside bounded range")
	}
	seen := make(map[string]struct{}, len(handoff.Candidates))
	for index, candidate := range handoff.Candidates {
		if !validOpaqueCanaryID(candidate.CandidateID) || !validUpperSHA256(candidate.CandidateIdentitySHA256) || !validUpperSHA256(candidate.CanaryReviewSHA256) {
			return fmt.Errorf("candidate request %d is invalid", index)
		}
		if _, exists := seen[candidate.CandidateID]; exists {
			return fmt.Errorf("duplicate handoff candidate %q", candidate.CandidateID)
		}
		seen[candidate.CandidateID] = struct{}{}
		if err := validateObservationRequirements(candidate.ObservationRequirements); err != nil {
			return fmt.Errorf("candidate %q observation requirements: %w", candidate.CandidateID, err)
		}
	}
	return nil
}

func validateFutureRuntimeEvidencePacket(packet FutureRuntimeEvidencePacket, handoff RuntimeEvidenceHandoff) (bool, error) {
	if packet.SchemaVersion != FutureRuntimeEvidencePacketSchemaVersion {
		return false, fmt.Errorf("unexpected schema %q", packet.SchemaVersion)
	}
	if packet.RuntimeEvidenceHandoffSHA256 != handoff.HandoffSHA256 {
		return false, fmt.Errorf("runtime evidence handoff binding drift")
	}
	if packet.EvaluationUnix < handoff.EvaluationUnix || packet.EvaluationUnix <= 0 {
		return false, fmt.Errorf("evaluation_unix predates the development handoff")
	}
	if packet.CollectionKind != RuntimeEvidenceCollectionSyntheticFixture && packet.CollectionKind != RuntimeEvidenceCollectionLocalWindows {
		return false, fmt.Errorf("unsupported collection_kind %q", packet.CollectionKind)
	}
	if !validUpperSHA256(packet.CollectorEvidenceSHA256) {
		return false, fmt.Errorf("collector evidence identity is invalid")
	}
	if len(packet.Candidates) != len(handoff.Candidates) || len(packet.Candidates) == 0 || len(packet.Candidates) > ValidatedSinglePlanEnvelope {
		return false, fmt.Errorf("candidate coverage mismatch")
	}
	if !validUpperSHA256(packet.PacketSHA256) || packet.PacketSHA256 != futureRuntimeEvidencePacketIdentity(packet) {
		return false, fmt.Errorf("packet_sha256 identity drift")
	}

	expected := make(map[string]RuntimeEvidenceCandidateRequest, len(handoff.Candidates))
	for _, candidate := range handoff.Candidates {
		expected[candidate.CandidateID] = candidate
	}
	seenCandidates := make(map[string]struct{}, len(packet.Candidates))
	allPass := true
	for index, candidate := range packet.Candidates {
		request, ok := expected[candidate.CandidateID]
		if !ok {
			return false, fmt.Errorf("candidate packet %d is outside the handoff", index)
		}
		if _, exists := seenCandidates[candidate.CandidateID]; exists {
			return false, fmt.Errorf("duplicate candidate packet %q", candidate.CandidateID)
		}
		seenCandidates[candidate.CandidateID] = struct{}{}
		if candidate.CandidateIdentitySHA256 != request.CandidateIdentitySHA256 || candidate.CanaryReviewSHA256 != request.CanaryReviewSHA256 {
			return false, fmt.Errorf("candidate %q identity or review binding drift", candidate.CandidateID)
		}
		if len(candidate.Observations) != len(request.ObservationRequirements) {
			return false, fmt.Errorf("candidate %q observation coverage mismatch", candidate.CandidateID)
		}
		required := make(map[string]struct{}, len(request.ObservationRequirements))
		for _, requirement := range request.ObservationRequirements {
			required[requirement] = struct{}{}
		}
		seenObservations := make(map[string]struct{}, len(candidate.Observations))
		for _, observation := range candidate.Observations {
			if _, ok := required[observation.Requirement]; !ok {
				return false, fmt.Errorf("candidate %q has unexpected observation requirement %q", candidate.CandidateID, observation.Requirement)
			}
			if _, exists := seenObservations[observation.Requirement]; exists {
				return false, fmt.Errorf("candidate %q duplicates observation requirement %q", candidate.CandidateID, observation.Requirement)
			}
			seenObservations[observation.Requirement] = struct{}{}
			if err := validateRuntimeEvidenceObservation(observation, packet.EvaluationUnix); err != nil {
				return false, fmt.Errorf("candidate %q observation %q: %w", candidate.CandidateID, observation.Requirement, err)
			}
			if observation.Status != RuntimeEvidenceObservationPass {
				allPass = false
			}
		}
	}
	if len(seenCandidates) != len(expected) {
		return false, fmt.Errorf("candidate coverage incomplete")
	}
	return allPass, nil
}

func validateRuntimeEvidenceObservation(observation RuntimeEvidenceObservation, evaluationUnix int64) error {
	if observation.Status != RuntimeEvidenceObservationPass && observation.Status != RuntimeEvidenceObservationFail && observation.Status != RuntimeEvidenceObservationUnavailable {
		return fmt.Errorf("unsupported status %q", observation.Status)
	}
	if !validUpperSHA256(observation.EvidenceSHA256) {
		return fmt.Errorf("evidence identity is invalid")
	}
	if observation.EvidenceBytes <= 0 || observation.EvidenceBytes > maxRuntimeEvidenceObservationBytes {
		return fmt.Errorf("evidence_bytes outside bounded range")
	}
	if observation.ObservedUnix <= 0 || observation.ObservedUnix > evaluationUnix || observation.TTLSeconds <= 0 {
		return fmt.Errorf("observation time or TTL is invalid")
	}
	if observation.ObservedUnix > math.MaxInt64-observation.TTLSeconds || observation.ObservedUnix+observation.TTLSeconds < evaluationUnix {
		return fmt.Errorf("observation evidence is stale")
	}
	if !observation.Trusted || !observation.Complete {
		return fmt.Errorf("observation evidence is untrusted or incomplete")
	}
	return nil
}

func futureRuntimeEvidencePacketIdentity(packet FutureRuntimeEvidencePacket) string {
	copyPacket := packet
	copyPacket.PacketSHA256 = ""
	copyPacket.Candidates = append([]RuntimeEvidenceCandidatePacket(nil), packet.Candidates...)
	for index := range copyPacket.Candidates {
		copyPacket.Candidates[index].Observations = append([]RuntimeEvidenceObservation(nil), copyPacket.Candidates[index].Observations...)
		sort.Slice(copyPacket.Candidates[index].Observations, func(i, j int) bool {
			return copyPacket.Candidates[index].Observations[i].Requirement < copyPacket.Candidates[index].Observations[j].Requirement
		})
	}
	sort.Slice(copyPacket.Candidates, func(i, j int) bool {
		return copyPacket.Candidates[i].CandidateID < copyPacket.Candidates[j].CandidateID
	})
	encoded, err := json.Marshal(copyPacket)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func runtimeEvidencePacketAdmissionIdentity(admission RuntimeEvidencePacketAdmission) string {
	copyAdmission := admission
	copyAdmission.AdmissionSHA256 = ""
	encoded, err := json.Marshal(copyAdmission)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
