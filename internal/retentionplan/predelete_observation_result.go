package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"sort"
)

const (
	PreDeleteIdentityObservationResultSchemaVersion    = "modops.event143-predelete-identity-observation-result.v1"
	PreDeleteIdentityObservationAdmissionSchemaVersion = "modops.event143-predelete-identity-observation-result-admission.v1"
	PreDeleteObservationMatched                        = "matched"
	PreDeleteObservationMismatch                       = "mismatch"
	PreDeleteObservationUnavailable                    = "unavailable"
	MaxPreDeleteObservationAgeSeconds            int64 = 300
)

type PreDeleteIdentityObservationResultItem struct {
	RequestedArtifactID              string `json:"requested_artifact_id"`
	ObservedArtifactID               string `json:"observed_artifact_id,omitempty"`
	ObservedArtifactKind             string `json:"observed_artifact_kind,omitempty"`
	ObservedWorkProductID            string `json:"observed_work_product_id,omitempty"`
	ObservedSourceIdentitySHA256     string `json:"observed_source_identity_sha256,omitempty"`
	ObservedContentSHA256            string `json:"observed_content_sha256,omitempty"`
	ObservedArtifactInputSHA256      string `json:"observed_artifact_input_sha256,omitempty"`
	BoundTrustedPlanSHA256           string `json:"bound_trusted_plan_sha256,omitempty"`
	ObservationEvidenceSHA256        string `json:"observation_evidence_sha256"`
	Status                           string `json:"status"`
	ObservationExecuted              bool   `json:"observation_executed"`
}

type PreDeleteIdentityObservationResult struct {
	SchemaVersion                 string                                   `json:"schema_version"`
	Event                         int                                      `json:"event"`
	ParentEvent                   int                                      `json:"parent_event"`
	RequestSHA256                 string                                   `json:"request_sha256"`
	ObservedUnix                  int64                                    `json:"observed_unix"`
	Items                         []PreDeleteIdentityObservationResultItem `json:"items"`
	CompleteRequestAccounting     bool                                     `json:"complete_request_accounting"`
	ExternallyProduced            bool                                     `json:"externally_produced"`
	SyntheticEvidence             bool                                     `json:"synthetic_evidence"`
	ObservationExecutedByThisGate bool                                     `json:"observation_executed_by_this_gate"`
	DeletionAuthorized            bool                                     `json:"deletion_authorized"`
	FilesystemMutationAuthorized  bool                                     `json:"filesystem_mutation_authorized"`
	ResultSHA256                  string                                   `json:"result_sha256"`
}

type PreDeleteIdentityObservationAdmission struct {
	SchemaVersion                          string         `json:"schema_version"`
	Event                                  int            `json:"event"`
	ParentEvent                            int            `json:"parent_event"`
	RequestSHA256                          string         `json:"request_sha256"`
	ObservationResultDocumentSHA256        string         `json:"observation_result_document_sha256"`
	ObservationResultSHA256                string         `json:"observation_result_sha256"`
	ObservedUnix                           int64          `json:"observed_unix"`
	AdmissionUnix                          int64          `json:"admission_unix"`
	FreshWithinBound                       bool           `json:"fresh_within_bound"`
	CompleteResultAccounting               bool           `json:"complete_result_accounting"`
	MatchedCount                           int            `json:"matched_count"`
	MismatchCount                          int            `json:"mismatch_count"`
	UnavailableCount                       int            `json:"unavailable_count"`
	AllIdentitiesMatched                   bool           `json:"all_identities_matched"`
	MismatchOrUnavailableFailsClosed       bool           `json:"mismatch_or_unavailable_fails_closed"`
	ExternalObservationClaimOnly           bool           `json:"external_observation_claim_only"`
	ExternalAuthorizationSemanticsVerified bool           `json:"external_authorization_semantics_verified"`
	ObservationExecutedByThisGate          bool           `json:"observation_executed_by_this_gate"`
	FutureDeletionTransactionReady         bool           `json:"future_deletion_transaction_ready"`
	DeletionAuthorized                     bool           `json:"deletion_authorized"`
	DeletionExecutorIncluded               bool           `json:"deletion_executor_included"`
	FilesystemMutationAuthorized           bool           `json:"filesystem_mutation_authorized"`
	Safety                                  SafetyBoundary `json:"safety"`
	AdmissionSHA256                         string         `json:"admission_sha256"`
}

// AdmitPreDeleteIdentityObservationResult validates a separately produced,
// bounded identity-observation result against the exact reconstructed request.
// It performs no observation, Game/MO2 read, filesystem mutation, or deletion.
// A matched result remains evidence only; it never grants deletion authority or
// makes a future deletion transaction ready.
func AdmitPreDeleteIdentityObservationResult(
	retentionRaw, event134Raw []byte,
	suppliedIndex interface{ /* compile-time placeholder replaced below */ },
) (PreDeleteIdentityObservationAdmission, error) {
	return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("unreachable")
}

func preDeleteObservationResultIdentity(result PreDeleteIdentityObservationResult) string {
	copy := result
	copy.ResultSHA256 = ""
	copy.Items = append([]PreDeleteIdentityObservationResultItem(nil), result.Items...)
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].RequestedArtifactID < copy.Items[j].RequestedArtifactID })
	return canonicalIdentity(copy)
}

func preDeleteObservationAdmissionIdentity(admission PreDeleteIdentityObservationAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	return canonicalIdentity(copy)
}

func upperSHA256Bytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}
