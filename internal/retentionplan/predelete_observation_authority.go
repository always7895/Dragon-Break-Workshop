package retentionplan

import (
	"fmt"
	"math"
	"sort"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const (
	PreDeleteObservationAuthorizationSchemaVersion                = "modops.event143-predelete-observation-authorization-provenance.v1"
	PreDeleteObservationAuthorizationAdmissionSchemaVersion       = "modops.event143-predelete-observation-authorization-provenance-admission.v1"
	PreDeleteObservationMethodReadOnlyIdentity                    = "read_only_identity_observation"
	MaxPreDeleteObservationAuthorizationTTLSeconds          int64 = 300
)

type PreDeleteObservationAuthorizationRecord struct {
	RequestedArtifactID                   string `json:"requested_artifact_id"`
	ObservationEvidenceSHA256             string `json:"observation_evidence_sha256"`
	ObservationStatus                     string `json:"observation_status"`
	ObserverAuthorityID                   string `json:"observer_authority_id"`
	ReviewerAuthorityID                   string `json:"reviewer_authority_id"`
	AuthorizationEvidenceSHA256           string `json:"authorization_evidence_sha256"`
	ProvenanceEvidenceSHA256              string `json:"provenance_evidence_sha256"`
	ReviewEvidenceSHA256                  string `json:"review_evidence_sha256"`
	AuthorizedAtUnix                      int64  `json:"authorized_at_unix"`
	TTLSeconds                            int64  `json:"ttl_seconds"`
	ObservationMethod                     string `json:"observation_method"`
	ReviewComplete                        bool   `json:"review_complete"`
	Revoked                               bool   `json:"revoked"`
	Synthetic                             bool   `json:"synthetic"`
	ReadOnlyIdentityObservationAuthorized bool   `json:"read_only_identity_observation_authorized"`
	FilesystemMutationAuthorized          bool   `json:"filesystem_mutation_authorized"`
	NetworkAccessAuthorized               bool   `json:"network_access_authorized"`
	RuntimeActionAuthorized               bool   `json:"runtime_action_authorized"`
}

type PreDeleteObservationAuthorization struct {
	SchemaVersion                       string                                    `json:"schema_version"`
	Event                               int                                       `json:"event"`
	ParentEvent                         int                                       `json:"parent_event"`
	ObservationAdmissionSHA256          string                                    `json:"observation_admission_sha256"`
	EvaluationUnix                      int64                                     `json:"evaluation_unix"`
	Records                             []PreDeleteObservationAuthorizationRecord `json:"records"`
	CompleteExecutedObservationCoverage bool                                      `json:"complete_executed_observation_coverage"`
	ExternallyReviewed                  bool                                      `json:"externally_reviewed"`
	SyntheticEvidence                   bool                                      `json:"synthetic_evidence"`
	AuthorizationSHA256                 string                                    `json:"authorization_sha256"`
}

type PreDeleteObservationAuthorizationAdmission struct {
	SchemaVersion                          string                                    `json:"schema_version"`
	Event                                  int                                       `json:"event"`
	ParentEvent                            int                                       `json:"parent_event"`
	ObservationAdmissionSHA256             string                                    `json:"observation_admission_sha256"`
	ObservationResultSHA256                string                                    `json:"observation_result_sha256"`
	AuthorizationDocumentSHA256            string                                    `json:"authorization_document_sha256"`
	AuthorizationSHA256                    string                                    `json:"authorization_sha256"`
	EvaluationUnix                         int64                                     `json:"evaluation_unix"`
	Records                                []PreDeleteObservationAuthorizationRecord `json:"records"`
	ExecutedObservationCount               int                                       `json:"executed_observation_count"`
	AuthorizedObservationCount             int                                       `json:"authorized_observation_count"`
	CompleteExecutedObservationCoverage    bool                                      `json:"complete_executed_observation_coverage"`
	ExactObservationSubjectBinding         bool                                      `json:"exact_observation_subject_binding"`
	AuthorizationPredatesObservation       bool                                      `json:"authorization_predates_observation"`
	IndependentObserverReviewer            bool                                      `json:"independent_observer_reviewer"`
	IndependentEvidenceIdentities          bool                                      `json:"independent_evidence_identities"`
	ExternalAuthorizationSemanticsVerified bool                                      `json:"external_authorization_semantics_verified"`
	AllIdentitiesMatched                   bool                                      `json:"all_identities_matched"`
	MismatchOrUnavailableFailsClosed       bool                                      `json:"mismatch_or_unavailable_fails_closed"`
	ExternalObservationClaimOnly           bool                                      `json:"external_observation_claim_only"`
	ObservationExecutedByThisGate          bool                                      `json:"observation_executed_by_this_gate"`
	GameMO2ReadAuthorizedByThisGate        bool                                      `json:"game_mo2_read_authorized_by_this_gate"`
	FutureDeletionTransactionReady         bool                                      `json:"future_deletion_transaction_ready"`
	DeletionAuthorized                     bool                                      `json:"deletion_authorized"`
	DeletionExecutorIncluded               bool                                      `json:"deletion_executor_included"`
	FilesystemMutationAuthorized           bool                                      `json:"filesystem_mutation_authorized"`
	Safety                                 SafetyBoundary                            `json:"safety"`
	AdmissionSHA256                        string                                    `json:"admission_sha256"`
}

// AdmitPreDeleteObservationAuthorization verifies external authorization and
// provenance semantics for every actually executed pre-delete identity
// observation. It reconstructs the exact validated observation-result admission,
// requires authorization to predate the observation, requires independent
// observer/reviewer identities and evidence, and permits only a bounded read-only
// identity-observation method. This gate performs no observation and grants no
// filesystem read/write, deletion, runtime, or production authority.
func AdmitPreDeleteObservationAuthorization(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw, observationResultRaw, observationAuthorizationRaw []byte,
	admissionUnix int64,
) (PreDeleteObservationAuthorizationAdmission, error) {
	observation, err := AdmitPreDeleteIdentityObservationResult(
		retentionRaw,
		event134Raw,
		suppliedIndex,
		semanticEvidenceRaw,
		semanticTrustRaw,
		authorityRegistryRaw,
		observationResultRaw,
		admissionUnix,
	)
	if err != nil {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation-result admission: %w", err)
	}
	if !validUpperSHA256(observation.AdmissionSHA256) || observation.AdmissionSHA256 != preDeleteObservationAdmissionIdentity(observation) {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation-result admission identity is invalid")
	}
	if !observation.FreshWithinBound || !observation.CompleteResultAccounting || !observation.MismatchOrUnavailableFailsClosed || !observation.ExternalObservationClaimOnly || observation.ExternalAuthorizationSemanticsVerified || observation.ObservationExecutedByThisGate || observation.FutureDeletionTransactionReady || observation.DeletionAuthorized || observation.DeletionExecutorIncluded || observation.FilesystemMutationAuthorized || safetyBoundaryOpened(observation.Safety) {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation-result admission boundary is invalid")
	}

	result, err := DecodeStrictJSONBytes[PreDeleteIdentityObservationResult](observationResultRaw)
	if err != nil {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("decode exact observation result: %w", err)
	}
	if result.ResultSHA256 != observation.ObservationResultSHA256 || result.ObservedUnix != observation.ObservedUnix {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation-result bytes do not reconstruct the exact admitted result")
	}

	document, err := DecodeStrictJSONBytes[PreDeleteObservationAuthorization](observationAuthorizationRaw)
	if err != nil {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization admission: %w", err)
	}
	if document.SchemaVersion != PreDeleteObservationAuthorizationSchemaVersion || document.Event != EventNumber || document.ParentEvent != ParentEventNumber {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("unexpected observation authorization identity")
	}
	if document.ObservationAdmissionSHA256 != observation.AdmissionSHA256 || !validUpperSHA256(document.ObservationAdmissionSHA256) {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization does not bind the exact observation admission")
	}
	if document.EvaluationUnix != admissionUnix || document.EvaluationUnix <= 0 || !document.CompleteExecutedObservationCoverage || !document.ExternallyReviewed || document.SyntheticEvidence {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization boundary is invalid")
	}
	if !validUpperSHA256(document.AuthorizationSHA256) || document.AuthorizationSHA256 != preDeleteObservationAuthorizationIdentity(document) {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization semantic identity is invalid")
	}

	executedItems := make(map[string]PreDeleteIdentityObservationResultItem, len(result.Items))
	executedCount := 0
	for _, item := range result.Items {
		if !item.ObservationExecuted {
			continue
		}
		if item.Status != PreDeleteObservationMatched && item.Status != PreDeleteObservationMismatch {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("executed observation has unsupported status")
		}
		if _, exists := executedItems[item.RequestedArtifactID]; exists {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("duplicate executed observation subject")
		}
		executedItems[item.RequestedArtifactID] = item
		executedCount++
	}
	if executedCount == 0 || executedCount > MaxArtifacts || len(document.Records) != executedCount {
		return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization executed-observation coverage mismatch")
	}
	for index, record := range document.Records {
		if index > 0 && document.Records[index-1].RequestedArtifactID >= record.RequestedArtifactID {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization records are not strictly sorted and unique")
		}
	}

	records := append([]PreDeleteObservationAuthorizationRecord(nil), document.Records...)
	sort.Slice(records, func(i, j int) bool { return records[i].RequestedArtifactID < records[j].RequestedArtifactID })
	seenEvidence := make(map[string]struct{}, executedCount*4)
	seenObserver := make(map[string]struct{}, executedCount)
	seenReviewer := make(map[string]struct{}, executedCount)
	for index, record := range records {
		if index > 0 && records[index-1].RequestedArtifactID >= record.RequestedArtifactID {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization records are not strictly sorted and unique")
		}
		item, exists := executedItems[record.RequestedArtifactID]
		if !exists {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization contains an unused subject")
		}
		if record.ObservationEvidenceSHA256 != item.ObservationEvidenceSHA256 || record.ObservationStatus != item.Status || !validUpperSHA256(record.ObservationEvidenceSHA256) {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization subject binding mismatch")
		}
		if !validOpaqueID(record.ObserverAuthorityID) || !validOpaqueID(record.ReviewerAuthorityID) || record.ObserverAuthorityID == record.ReviewerAuthorityID {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observer/reviewer authority identities are invalid or not independent")
		}
		if _, exists := seenObserver[record.ReviewerAuthorityID]; exists {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("reviewer identity is reused as observer authority")
		}
		if _, exists := seenReviewer[record.ObserverAuthorityID]; exists {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observer identity is reused as reviewer authority")
		}
		seenObserver[record.ObserverAuthorityID] = struct{}{}
		seenReviewer[record.ReviewerAuthorityID] = struct{}{}
		if !record.ReviewComplete || record.Revoked || record.Synthetic || !record.ReadOnlyIdentityObservationAuthorized || record.FilesystemMutationAuthorized || record.NetworkAccessAuthorized || record.RuntimeActionAuthorized || record.ObservationMethod != PreDeleteObservationMethodReadOnlyIdentity {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization scope is incomplete, revoked, synthetic, or exceeds read-only identity observation")
		}
		if record.AuthorizedAtUnix <= 0 || record.AuthorizedAtUnix > result.ObservedUnix || record.TTLSeconds <= 0 || record.TTLSeconds > MaxPreDeleteObservationAuthorizationTTLSeconds || record.AuthorizedAtUnix > math.MaxInt64-record.TTLSeconds || result.ObservedUnix > record.AuthorizedAtUnix+record.TTLSeconds {
			return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization did not validly cover the observation time")
		}
		for _, evidence := range []string{record.AuthorizationEvidenceSHA256, record.ProvenanceEvidenceSHA256, record.ReviewEvidenceSHA256} {
			if !validUpperSHA256(evidence) || evidence == record.ObservationEvidenceSHA256 {
				return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization contains invalid or non-independent evidence identity")
			}
			if _, exists := seenEvidence[evidence]; exists {
				return PreDeleteObservationAuthorizationAdmission{}, fmt.Errorf("observation authorization evidence identity is reused")
			}
			seenEvidence[evidence] = struct{}{}
		}
	}

	admission := PreDeleteObservationAuthorizationAdmission{
		SchemaVersion:                          PreDeleteObservationAuthorizationAdmissionSchemaVersion,
		Event:                                  EventNumber,
		ParentEvent:                            ParentEventNumber,
		ObservationAdmissionSHA256:             observation.AdmissionSHA256,
		ObservationResultSHA256:                observation.ObservationResultSHA256,
		AuthorizationDocumentSHA256:            upperSHA256Bytes(observationAuthorizationRaw),
		AuthorizationSHA256:                    document.AuthorizationSHA256,
		EvaluationUnix:                         admissionUnix,
		Records:                                records,
		ExecutedObservationCount:               executedCount,
		AuthorizedObservationCount:             len(records),
		CompleteExecutedObservationCoverage:    true,
		ExactObservationSubjectBinding:         true,
		AuthorizationPredatesObservation:       true,
		IndependentObserverReviewer:            true,
		IndependentEvidenceIdentities:          true,
		ExternalAuthorizationSemanticsVerified: true,
		AllIdentitiesMatched:                   observation.AllIdentitiesMatched,
		MismatchOrUnavailableFailsClosed:       true,
		ExternalObservationClaimOnly:           true,
		ObservationExecutedByThisGate:          false,
		GameMO2ReadAuthorizedByThisGate:        false,
		FutureDeletionTransactionReady:         false,
		DeletionAuthorized:                     false,
		DeletionExecutorIncluded:               false,
		FilesystemMutationAuthorized:           false,
		Safety:                                 observation.Safety,
	}
	admission.AdmissionSHA256 = preDeleteObservationAuthorizationAdmissionIdentity(admission)
	return admission, nil
}

func preDeleteObservationAuthorizationIdentity(document PreDeleteObservationAuthorization) string {
	copy := document
	copy.AuthorizationSHA256 = ""
	copy.Records = append([]PreDeleteObservationAuthorizationRecord(nil), document.Records...)
	sort.Slice(copy.Records, func(i, j int) bool { return copy.Records[i].RequestedArtifactID < copy.Records[j].RequestedArtifactID })
	return canonicalIdentity(copy)
}

func preDeleteObservationAuthorizationAdmissionIdentity(admission PreDeleteObservationAuthorizationAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	copy.Records = append([]PreDeleteObservationAuthorizationRecord(nil), admission.Records...)
	sort.Slice(copy.Records, func(i, j int) bool { return copy.Records[i].RequestedArtifactID < copy.Records[j].RequestedArtifactID })
	return canonicalIdentity(copy)
}
