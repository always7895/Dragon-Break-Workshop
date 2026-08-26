package retentionplan

import (
	"crypto/sha256"
	"fmt"
	"sort"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const SemanticEvidenceRawAdmissionSchemaVersion = "modops.event143-retention-semantic-evidence-raw-admission.v1"

type SemanticEvidenceRawAdmission struct {
	SchemaVersion                      string                    `json:"schema_version"`
	Event                              int                       `json:"event"`
	ParentEvent                        int                       `json:"parent_event"`
	SemanticEvidenceRawSHA256          string                    `json:"semantic_evidence_raw_sha256"`
	SemanticEvidenceBundleSHA256       string                    `json:"semantic_evidence_bundle_sha256"`
	TypedAdmission                     SemanticEvidenceAdmission `json:"typed_admission"`
	StrictRawJSONAdmission             bool                      `json:"strict_raw_json_admission"`
	ExactRawByteBinding                bool                      `json:"exact_raw_byte_binding"`
	SemanticEvidenceTypingComplete     bool                      `json:"semantic_evidence_typing_complete"`
	SemanticEvidenceTrustComplete      bool                      `json:"semantic_evidence_trust_complete"`
	CallerSemanticClaimsAuthoritative  bool                      `json:"caller_semantic_claims_authoritative"`
	StrictAdmissionSafeToDeleteEnabled bool                      `json:"strict_admission_safe_to_delete_enabled"`
	DeletionExecutorIncluded           bool                      `json:"deletion_executor_included"`
	Safety                             SafetyBoundary            `json:"safety"`
	AdmissionSHA256                    string                    `json:"admission_sha256"`
}

// BuildWithTypedSemanticEvidenceRaw adds strict raw-JSON admission and exact
// byte binding around the already validated typed semantic-evidence builder.
// This subgate proves only that the semantic bundle admitted by the CLI is the
// exact bounded byte sequence that was decoded and typed. It intentionally
// does not establish evidence trust or enable SAFE_TO_DELETE.
func BuildWithTypedSemanticEvidenceRaw(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw []byte,
) (SemanticEvidenceRawAdmission, error) {
	bundle, err := DecodeStrictJSONBytes[SemanticEvidenceBundle](semanticEvidenceRaw)
	if err != nil {
		return SemanticEvidenceRawAdmission{}, fmt.Errorf("Event143 semantic evidence input: %w", err)
	}
	typed, err := BuildWithTypedSemanticEvidence(retentionRaw, event134Raw, suppliedIndex, bundle)
	if err != nil {
		return SemanticEvidenceRawAdmission{}, err
	}
	if !validUpperSHA256(typed.AdmissionSHA256) || typed.AdmissionSHA256 != semanticEvidenceAdmissionIdentity(typed) {
		return SemanticEvidenceRawAdmission{}, fmt.Errorf("typed semantic evidence admission identity is invalid")
	}
	if typed.SemanticEvidenceBundleSHA256 != canonicalSemanticEvidenceBundleIdentity(bundle) {
		return SemanticEvidenceRawAdmission{}, fmt.Errorf("typed semantic evidence canonical identity mismatch")
	}
	if !typed.SemanticEvidenceTypingComplete || typed.SemanticEvidenceTrustComplete || typed.CallerSemanticClaimsAuthoritative || typed.StrictAdmissionSafeToDeleteEnabled || typed.DeletionExecutorIncluded || safetyBoundaryOpened(typed.Safety) {
		return SemanticEvidenceRawAdmission{}, fmt.Errorf("typed semantic evidence admission overclaims trust or execution authority")
	}

	rawSum := sha256.Sum256(semanticEvidenceRaw)
	result := SemanticEvidenceRawAdmission{
		SchemaVersion:                      SemanticEvidenceRawAdmissionSchemaVersion,
		Event:                              EventNumber,
		ParentEvent:                        ParentEventNumber,
		SemanticEvidenceRawSHA256:          upperHex(rawSum[:]),
		SemanticEvidenceBundleSHA256:       typed.SemanticEvidenceBundleSHA256,
		TypedAdmission:                     typed,
		StrictRawJSONAdmission:             true,
		ExactRawByteBinding:                true,
		SemanticEvidenceTypingComplete:     true,
		SemanticEvidenceTrustComplete:      false,
		CallerSemanticClaimsAuthoritative:  false,
		StrictAdmissionSafeToDeleteEnabled: false,
		DeletionExecutorIncluded:           false,
		Safety:                             typed.Safety,
	}
	result.AdmissionSHA256 = semanticEvidenceRawAdmissionIdentity(result)
	return result, nil
}

func canonicalSemanticEvidenceBundleIdentity(bundle SemanticEvidenceBundle) string {
	copy := bundle
	copy.Records = append([]SemanticEvidenceRecord(nil), bundle.Records...)
	sort.Slice(copy.Records, func(i, j int) bool {
		if copy.Records[i].ArtifactID != copy.Records[j].ArtifactID {
			return copy.Records[i].ArtifactID < copy.Records[j].ArtifactID
		}
		if copy.Records[i].Kind != copy.Records[j].Kind {
			return copy.Records[i].Kind < copy.Records[j].Kind
		}
		return copy.Records[i].ID < copy.Records[j].ID
	})
	return canonicalIdentity(copy)
}

func semanticEvidenceRawAdmissionIdentity(admission SemanticEvidenceRawAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	return canonicalIdentity(copy)
}
