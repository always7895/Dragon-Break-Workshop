package retentionplan

import (
	"fmt"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const (
	SemanticEvidenceBundleSchemaVersion    = "modops.event143-retention-semantic-evidence-bundle.v1"
	SemanticEvidenceAdmissionSchemaVersion = "modops.event143-retention-semantic-evidence-admission.v1"
	MaxSemanticEvidenceRecords             = MaxArtifacts * 4
)

const (
	SemanticKindInstalledState      = "installed_state"
	SemanticKindReplacementCoverage = "replacement_coverage"
	SemanticKindRollback             = "rollback"
	SemanticKindModsetFreeze         = "modset_freeze"
)

const (
	SemanticOutcomeComplete   = "complete"
	SemanticOutcomeIncomplete = "incomplete"
	SemanticOutcomeUnknown    = "unknown"
)

const BlockSemanticEvidenceTrust = "semantic_evidence_trust_incomplete"

type SemanticEvidenceRecord struct {
	ID                   string `json:"id"`
	ArtifactID           string `json:"artifact_id"`
	WorkProductID        string `json:"work_product_id"`
	SubjectContentSHA256 string `json:"subject_content_sha256"`
	Kind                 string `json:"kind"`
	Outcome              string `json:"outcome"`
	EvidenceSHA256       string `json:"evidence_sha256"`
	ObservedAtUnix       int64  `json:"observed_at_unix"`
	ExpiresAtUnix        int64  `json:"expires_at_unix"`
}

type SemanticEvidenceBundle struct {
	SchemaVersion  string                   `json:"schema_version"`
	EvaluationUnix int64                    `json:"evaluation_unix"`
	Records        []SemanticEvidenceRecord `json:"records"`
}

type TypedArtifactSemanticEvidence struct {
	ArtifactID            string                   `json:"artifact_id"`
	WorkProductID         string                   `json:"work_product_id"`
	SubjectContentSHA256  string                   `json:"subject_content_sha256"`
	Records               []SemanticEvidenceRecord `json:"records"`
	CompleteKindCoverage  bool                     `json:"complete_kind_coverage"`
	EvidenceTypingComplete bool                    `json:"evidence_typing_complete"`
}

type SemanticEvidenceAdmission struct {
	SchemaVersion                       string                          `json:"schema_version"`
	Event                               int                             `json:"event"`
	ParentEvent                         int                             `json:"parent_event"`
	BaseAdmissionSHA256                 string                          `json:"base_admission_sha256"`
	SemanticEvidenceBundleSHA256        string                          `json:"semantic_evidence_bundle_sha256"`
	Artifacts                           []TypedArtifactSemanticEvidence `json:"artifacts"`
	DerivedPlan                         Plan                            `json:"derived_plan"`
	CompleteArtifactCoverage            bool                            `json:"complete_artifact_coverage"`
	SemanticEvidenceTypingComplete      bool                            `json:"semantic_evidence_typing_complete"`
	SemanticEvidenceTrustComplete       bool                            `json:"semantic_evidence_trust_complete"`
	CallerSemanticClaimsAuthoritative   bool                            `json:"caller_semantic_claims_authoritative"`
	StrictAdmissionSafeToDeleteEnabled  bool                            `json:"strict_admission_safe_to_delete_enabled"`
	DeletionExecutorIncluded            bool                            `json:"deletion_executor_included"`
	Safety                              SafetyBoundary                  `json:"safety"`
	AdmissionSHA256                     string                          `json:"admission_sha256"`
}

// BuildWithTypedSemanticEvidence interprets the four retention evidence
// surfaces through typed records that are bound to the exact Event134 evidence
// identities already admitted by BuildBoundToEvent134Raw. This subgate proves
// complete typed coverage only. It intentionally does not establish evidence
// trust or enable SAFE_TO_DELETE; a later independently validated trust gate is
// required before any deletion classification may survive strict admission.
func BuildWithTypedSemanticEvidence(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	bundle SemanticEvidenceBundle,
) (SemanticEvidenceAdmission, error) {
	base, err := BuildBoundToEvent134Raw(retentionRaw, event134Raw, suppliedIndex)
	if err != nil {
		return SemanticEvidenceAdmission{}, fmt.Errorf("base Event143 strict admission: %w", err)
	}
	if !validUpperSHA256(base.AdmissionSHA256) || base.AdmissionSHA256 != admissionIdentity(base) || !base.StrictRawJSONCLIAdmission || !base.ExactUpstreamArchiveEvidenceBinding || !base.UpstreamEvidenceSubjectBindingVerified {
		return SemanticEvidenceAdmission{}, fmt.Errorf("base Event143 strict admission identity or evidence binding is invalid")
	}
	if base.SemanticEvidenceTypingComplete || base.StrictAdmissionSafeToDeleteEnabled || base.CallerExactIdentityClaimAuthoritative {
		return SemanticEvidenceAdmission{}, fmt.Errorf("base Event143 strict admission overclaims semantic authority")
	}
	if safetyBoundaryOpened(base.Safety) {
		return SemanticEvidenceAdmission{}, fmt.Errorf("base Event143 safety boundary is open")
	}

	input, err := DecodeStrictJSONBytes[InputDocument](retentionRaw)
	if err != nil {
		return SemanticEvidenceAdmission{}, fmt.Errorf("decode exact retention input: %w", err)
	}
	if bundle.SchemaVersion != SemanticEvidenceBundleSchemaVersion {
		return SemanticEvidenceAdmission{}, fmt.Errorf("unexpected semantic evidence schema_version %q", bundle.SchemaVersion)
	}
	if bundle.EvaluationUnix != input.EvaluationUnix || bundle.EvaluationUnix <= 0 {
		return SemanticEvidenceAdmission{}, fmt.Errorf("semantic evidence evaluation time does not match retention input")
	}
	if len(bundle.Records) != len(input.Artifacts)*4 || len(bundle.Records) == 0 || len(bundle.Records) > MaxSemanticEvidenceRecords {
		return SemanticEvidenceAdmission{}, fmt.Errorf("semantic evidence record count does not provide exact four-kind artifact coverage")
	}

	artifactsByID := make(map[string]Artifact, len(input.Artifacts))
	for _, artifact := range input.Artifacts {
		artifactsByID[artifact.ID] = artifact
	}

	records := append([]SemanticEvidenceRecord(nil), bundle.Records...)
	sort.Slice(records, func(i, j int) bool {
		if records[i].ArtifactID != records[j].ArtifactID {
			return records[i].ArtifactID < records[j].ArtifactID
		}
		if records[i].Kind != records[j].Kind {
			return records[i].Kind < records[j].Kind
		}
		return records[i].ID < records[j].ID
	})
	seenIDs := make(map[string]struct{}, len(records))
	seenKinds := make(map[string]struct{}, len(records))
	byArtifact := make(map[string][]SemanticEvidenceRecord, len(input.Artifacts))
	for _, record := range records {
		if !validOpaqueID(record.ID) {
			return SemanticEvidenceAdmission{}, fmt.Errorf("invalid semantic evidence id %q", record.ID)
		}
		if _, exists := seenIDs[record.ID]; exists {
			return SemanticEvidenceAdmission{}, fmt.Errorf("duplicate semantic evidence id %q", record.ID)
		}
		seenIDs[record.ID] = struct{}{}
		artifact, exists := artifactsByID[record.ArtifactID]
		if !exists {
			return SemanticEvidenceAdmission{}, fmt.Errorf("semantic evidence references unknown artifact %q", record.ArtifactID)
		}
		if record.WorkProductID != artifact.WorkProductID || strings.ToUpper(record.SubjectContentSHA256) != artifact.ContentSHA256 {
			return SemanticEvidenceAdmission{}, fmt.Errorf("semantic evidence subject binding mismatch for artifact %q", record.ArtifactID)
		}
		if !validUpperSHA256(record.SubjectContentSHA256) || !validUpperSHA256(record.EvidenceSHA256) {
			return SemanticEvidenceAdmission{}, fmt.Errorf("semantic evidence identity is invalid for artifact %q", record.ArtifactID)
		}
		if record.ObservedAtUnix <= 0 || record.ExpiresAtUnix <= record.ObservedAtUnix || bundle.EvaluationUnix < record.ObservedAtUnix || bundle.EvaluationUnix > record.ExpiresAtUnix {
			return SemanticEvidenceAdmission{}, fmt.Errorf("semantic evidence is stale or has an invalid validity interval for artifact %q", record.ArtifactID)
		}
		if err := validateSemanticEvidenceRecord(record, artifact); err != nil {
			return SemanticEvidenceAdmission{}, fmt.Errorf("artifact %q: %w", record.ArtifactID, err)
		}
		key := record.ArtifactID + "\x00" + record.Kind
		if _, exists := seenKinds[key]; exists {
			return SemanticEvidenceAdmission{}, fmt.Errorf("duplicate semantic evidence kind %q for artifact %q", record.Kind, record.ArtifactID)
		}
		seenKinds[key] = struct{}{}
		byArtifact[record.ArtifactID] = append(byArtifact[record.ArtifactID], record)
	}

	derived := input
	derived.Artifacts = append([]Artifact(nil), input.Artifacts...)
	typedArtifacts := make([]TypedArtifactSemanticEvidence, 0, len(derived.Artifacts))
	for index := range derived.Artifacts {
		artifact := &derived.Artifacts[index]
		recordSet := append([]SemanticEvidenceRecord(nil), byArtifact[artifact.ID]...)
		if len(recordSet) != 4 || !hasAllSemanticEvidenceKinds(recordSet) {
			return SemanticEvidenceAdmission{}, fmt.Errorf("artifact %q lacks exact semantic evidence kind coverage", artifact.ID)
		}
		artifact.ExactIdentityVerified = true
		artifact.InstalledStateVerified = false
		artifact.ReplacementCoverageComplete = false
		artifact.RollbackEvidenceComplete = false
		artifact.ModsetFreezeEvidenceComplete = false
		for _, record := range recordSet {
			switch record.Kind {
			case SemanticKindInstalledState:
				artifact.InstalledState = record.Outcome
				artifact.InstalledStateVerified = record.Outcome != InstalledUnknown
			case SemanticKindReplacementCoverage:
				artifact.ReplacementState = record.Outcome
				artifact.ReplacementCoverageComplete = record.Outcome == ReplacementFullyReplaced
			case SemanticKindRollback:
				artifact.RollbackEvidenceComplete = record.Outcome == SemanticOutcomeComplete
			case SemanticKindModsetFreeze:
				artifact.ModsetFreezeEvidenceComplete = record.Outcome == SemanticOutcomeComplete
			}
		}
		typedArtifacts = append(typedArtifacts, TypedArtifactSemanticEvidence{
			ArtifactID:             artifact.ID,
			WorkProductID:          artifact.WorkProductID,
			SubjectContentSHA256:   artifact.ContentSHA256,
			Records:                recordSet,
			CompleteKindCoverage:   true,
			EvidenceTypingComplete: true,
		})
	}
	sort.Slice(typedArtifacts, func(i, j int) bool { return typedArtifacts[i].ArtifactID < typedArtifacts[j].ArtifactID })

	plan, err := Build(derived)
	if err != nil {
		return SemanticEvidenceAdmission{}, fmt.Errorf("build typed semantic retention plan: %w", err)
	}
	downgradeUntrustedSafeToDelete(&plan)

	canonicalBundle := bundle
	canonicalBundle.Records = records
	result := SemanticEvidenceAdmission{
		SchemaVersion:                      SemanticEvidenceAdmissionSchemaVersion,
		Event:                              EventNumber,
		ParentEvent:                        ParentEventNumber,
		BaseAdmissionSHA256:                base.AdmissionSHA256,
		SemanticEvidenceBundleSHA256:       canonicalIdentity(canonicalBundle),
		Artifacts:                          typedArtifacts,
		DerivedPlan:                        plan,
		CompleteArtifactCoverage:           true,
		SemanticEvidenceTypingComplete:     true,
		SemanticEvidenceTrustComplete:      false,
		CallerSemanticClaimsAuthoritative:  false,
		StrictAdmissionSafeToDeleteEnabled: false,
		DeletionExecutorIncluded:           false,
		Safety:                             base.Safety,
	}
	result.AdmissionSHA256 = semanticEvidenceAdmissionIdentity(result)
	return result, nil
}

func validateSemanticEvidenceRecord(record SemanticEvidenceRecord, artifact Artifact) error {
	expectedEvidence := ""
	switch record.Kind {
	case SemanticKindInstalledState:
		expectedEvidence = artifact.InstalledStateEvidenceSHA256
		if !validInstalledState(record.Outcome) {
			return fmt.Errorf("invalid installed-state outcome %q", record.Outcome)
		}
	case SemanticKindReplacementCoverage:
		expectedEvidence = artifact.ReplacementCoverageSHA256
		if !validReplacementState(record.Outcome) {
			return fmt.Errorf("invalid replacement-coverage outcome %q", record.Outcome)
		}
	case SemanticKindRollback, SemanticKindModsetFreeze:
		if record.Kind == SemanticKindRollback {
			expectedEvidence = artifact.RollbackEvidenceSHA256
		} else {
			expectedEvidence = artifact.ModsetFreezeEvidenceSHA256
		}
		if record.Outcome != SemanticOutcomeComplete && record.Outcome != SemanticOutcomeIncomplete && record.Outcome != SemanticOutcomeUnknown {
			return fmt.Errorf("invalid %s outcome %q", record.Kind, record.Outcome)
		}
	default:
		return fmt.Errorf("unsupported semantic evidence kind %q", record.Kind)
	}
	if expectedEvidence == "" || record.EvidenceSHA256 != expectedEvidence {
		return fmt.Errorf("%s evidence identity does not match the exact Event134-bound retention evidence", record.Kind)
	}
	return nil
}

func hasAllSemanticEvidenceKinds(records []SemanticEvidenceRecord) bool {
	seen := map[string]bool{}
	for _, record := range records {
		seen[record.Kind] = true
	}
	return seen[SemanticKindInstalledState] && seen[SemanticKindReplacementCoverage] && seen[SemanticKindRollback] && seen[SemanticKindModsetFreeze]
}

func downgradeUntrustedSafeToDelete(plan *Plan) {
	for index := range plan.Decisions {
		decision := &plan.Decisions[index]
		if decision.Disposition != DispositionSafeToDelete {
			continue
		}
		decision.Disposition = DispositionKeepUntilFreeze
		decision.Blockers = append(decision.Blockers, BlockSemanticEvidenceTrust)
		sort.Strings(decision.Blockers)
		decision.ImmediatePreDeleteRevalidation = false
		decision.DeletionAuthorized = false
		plan.Counts.SafeToDelete--
		plan.Counts.KeepUntilModsetFreeze++
	}
	plan.PlanSHA256 = planIdentity(*plan)
}

func semanticEvidenceAdmissionIdentity(admission SemanticEvidenceAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	copy.Artifacts = append([]TypedArtifactSemanticEvidence(nil), admission.Artifacts...)
	sort.Slice(copy.Artifacts, func(i, j int) bool { return copy.Artifacts[i].ArtifactID < copy.Artifacts[j].ArtifactID })
	for index := range copy.Artifacts {
		copy.Artifacts[index].Records = append([]SemanticEvidenceRecord(nil), copy.Artifacts[index].Records...)
		sort.Slice(copy.Artifacts[index].Records, func(i, j int) bool {
			if copy.Artifacts[index].Records[i].Kind != copy.Artifacts[index].Records[j].Kind {
				return copy.Artifacts[index].Records[i].Kind < copy.Artifacts[index].Records[j].Kind
			}
			return copy.Artifacts[index].Records[i].ID < copy.Artifacts[index].Records[j].ID
		})
	}
	return canonicalIdentity(copy)
}

func safetyBoundaryOpened(s SafetyBoundary) bool {
	return !s.DevelopmentOnly || !s.PlanningOnly || s.DeletionAuthorized || s.FilesystemWriteAuthorized || s.GameOrMO2ReadAuthorized || s.ProviderCallsAuthorized || s.NetworkCallsAuthorized || s.ProcessTerminationAuthorized || s.InstallationAuthorized || s.FormalProfileWriteAuthorized || s.MODActivationAuthorized || s.LOOTExecutionAuthorized || s.LoadOrderApplyAuthorized || s.RuntimeSupervisorIntegrationAuthorized || s.CloudAutomaticInvocation || s.SourcePromotionToMainAuthorized || s.PublicSnapshotAuthorized
}
