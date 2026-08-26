package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
)

// Build constructs a deterministic, execution-neutral redundancy and retention
// plan. SAFE_TO_DELETE is a classification only: it never authorizes deletion
// and always requires immediate identity revalidation by a separately
// authorized future transaction.
func Build(input InputDocument) (Plan, error) {
	if err := validateInput(input); err != nil {
		return Plan{}, err
	}

	artifacts := append([]Artifact(nil), input.Artifacts...)
	sort.Slice(artifacts, func(i, j int) bool { return artifacts[i].ID < artifacts[j].ID })

	plan := Plan{
		SchemaVersion:                            PlanSchemaVersion,
		Event:                                    EventNumber,
		ParentEvent:                              ParentEventNumber,
		EvaluationUnix:                           input.EvaluationUnix,
		Decisions:                                make([]Decision, 0, len(artifacts)),
		CompleteArtifactAccounting:               true,
		ImmediatePreDeleteRevalidationRequired:   true,
		DeletionExecutorIncluded:                 false,
		Safety: SafetyBoundary{
			DevelopmentOnly: true,
			PlanningOnly:    true,
		},
	}

	for _, artifact := range artifacts {
		decision := classify(artifact)
		plan.Decisions = append(plan.Decisions, decision)
		switch decision.Disposition {
		case DispositionRetainActive:
			plan.Counts.RetainActive++
		case DispositionRetainProjectEvidence:
			plan.Counts.RetainProjectEvidence++
		case DispositionRetainRollback:
			plan.Counts.RetainRollback++
		case DispositionKeepUntilFreeze:
			plan.Counts.KeepUntilModsetFreeze++
		case DispositionSafeToDelete:
			plan.Counts.SafeToDelete++
		default:
			return Plan{}, fmt.Errorf("internal error: unsupported disposition %q", decision.Disposition)
		}
	}
	plan.Counts.Artifacts = len(plan.Decisions)
	plan.PlanSHA256 = planIdentity(plan)
	return plan, nil
}

func classify(artifact Artifact) Decision {
	decision := Decision{
		ArtifactID:           artifact.ID,
		ArtifactKind:         artifact.Kind,
		SourceIdentitySHA256: artifact.SourceIdentitySHA256,
		ContentSHA256:        artifact.ContentSHA256,
		DeletionAuthorized:   false,
	}

	if artifact.ProjectEvidenceRequired || isProjectEvidenceKind(artifact.Kind) {
		decision.Disposition = DispositionRetainProjectEvidence
		return decision
	}
	if artifact.RollbackMaterialRequired || artifact.Kind == KindRollbackMaterial {
		decision.Disposition = DispositionRetainRollback
		return decision
	}
	if artifact.InstalledStateVerified && (artifact.InstalledState == InstalledActive || artifact.InstalledState == InstalledInactive) {
		decision.Disposition = DispositionRetainActive
		return decision
	}

	blockers := make([]string, 0, 5)
	if !artifact.ExactIdentityVerified {
		blockers = append(blockers, BlockIdentityUnverified)
	}
	if !artifact.InstalledStateVerified || artifact.InstalledState == InstalledUnknown {
		blockers = append(blockers, BlockInstalledStateUnknown)
	}
	if artifact.ReplacementState != ReplacementFullyReplaced || !artifact.ReplacementCoverageComplete {
		blockers = append(blockers, BlockReplacementIncomplete)
	}
	if !artifact.RollbackEvidenceComplete {
		blockers = append(blockers, BlockRollbackEvidenceMissing)
	}
	if !artifact.ModsetFreezeEvidenceComplete {
		blockers = append(blockers, BlockModsetFreezeMissing)
	}
	sort.Strings(blockers)

	if len(blockers) != 0 || artifact.InstalledState != InstalledNotInstalled {
		decision.Disposition = DispositionKeepUntilFreeze
		decision.Blockers = blockers
		return decision
	}

	decision.Disposition = DispositionSafeToDelete
	decision.ImmediatePreDeleteRevalidation = true
	return decision
}

func validateInput(input InputDocument) error {
	if input.SchemaVersion != InputSchemaVersion {
		return fmt.Errorf("unexpected schema_version %q", input.SchemaVersion)
	}
	if input.EvaluationUnix <= 0 {
		return fmt.Errorf("evaluation_unix must be positive")
	}
	if len(input.Artifacts) == 0 || len(input.Artifacts) > MaxArtifacts {
		return fmt.Errorf("artifact count outside bounded range")
	}

	seen := make(map[string]struct{}, len(input.Artifacts))
	for index, artifact := range input.Artifacts {
		if err := validateArtifact(artifact); err != nil {
			return fmt.Errorf("artifact %d: %w", index, err)
		}
		if _, exists := seen[artifact.ID]; exists {
			return fmt.Errorf("duplicate artifact id %q", artifact.ID)
		}
		seen[artifact.ID] = struct{}{}
	}
	return nil
}

func validateArtifact(artifact Artifact) error {
	if !validOpaqueID(artifact.ID) {
		return fmt.Errorf("invalid id %q", artifact.ID)
	}
	if !validArtifactKind(artifact.Kind) {
		return fmt.Errorf("unsupported kind %q", artifact.Kind)
	}
	if !validUpperSHA256(artifact.SourceIdentitySHA256) || !validUpperSHA256(artifact.ContentSHA256) {
		return fmt.Errorf("invalid exact identity")
	}
	if artifact.SizeBytes == 0 {
		return fmt.Errorf("size_bytes must be positive")
	}
	if !validInstalledState(artifact.InstalledState) {
		return fmt.Errorf("unsupported installed_state %q", artifact.InstalledState)
	}
	if !validReplacementState(artifact.ReplacementState) {
		return fmt.Errorf("unsupported replacement_state %q", artifact.ReplacementState)
	}
	if artifact.ReplacementCoverageComplete && !validUpperSHA256(artifact.ReplacementCoverageSHA256) {
		return fmt.Errorf("complete replacement coverage requires exact evidence identity")
	}
	if !artifact.ReplacementCoverageComplete && artifact.ReplacementCoverageSHA256 != "" && !validUpperSHA256(artifact.ReplacementCoverageSHA256) {
		return fmt.Errorf("invalid replacement coverage identity")
	}
	if artifact.RollbackEvidenceComplete && !validUpperSHA256(artifact.RollbackEvidenceSHA256) {
		return fmt.Errorf("complete rollback evidence requires exact evidence identity")
	}
	if !artifact.RollbackEvidenceComplete && artifact.RollbackEvidenceSHA256 != "" && !validUpperSHA256(artifact.RollbackEvidenceSHA256) {
		return fmt.Errorf("invalid rollback evidence identity")
	}
	if artifact.ModsetFreezeEvidenceComplete && !validUpperSHA256(artifact.ModsetFreezeEvidenceSHA256) {
		return fmt.Errorf("complete mod-set freeze evidence requires exact evidence identity")
	}
	if !artifact.ModsetFreezeEvidenceComplete && artifact.ModsetFreezeEvidenceSHA256 != "" && !validUpperSHA256(artifact.ModsetFreezeEvidenceSHA256) {
		return fmt.Errorf("invalid mod-set freeze evidence identity")
	}
	if artifact.ProjectEvidenceRequired && artifact.RollbackMaterialRequired {
		return fmt.Errorf("artifact cannot be both project evidence and rollback material")
	}
	return nil
}

func validArtifactKind(kind string) bool {
	switch kind {
	case KindModArchive, KindTranslationPackage, KindCompatibilityPatch, KindGeneratedOutput, KindProjectEvidence, KindRollbackMaterial, KindHistoricalEvidence:
		return true
	default:
		return false
	}
}

func isProjectEvidenceKind(kind string) bool {
	return kind == KindProjectEvidence || kind == KindHistoricalEvidence
}

func validInstalledState(state string) bool {
	switch state {
	case InstalledNotInstalled, InstalledInactive, InstalledActive, InstalledUnknown:
		return true
	default:
		return false
	}
}

func validReplacementState(state string) bool {
	switch state {
	case ReplacementNotApplicable, ReplacementFullyReplaced, ReplacementPartial, ReplacementUnknown:
		return true
	default:
		return false
	}
}

func validOpaqueID(value string) bool {
	if len(value) == 0 || len(value) > 128 {
		return false
	}
	for _, r := range value {
		if (r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') || (r >= '0' && r <= '9') || r == '.' || r == '_' || r == ':' || r == '-' {
			continue
		}
		return false
	}
	return true
}

func validUpperSHA256(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, r := range value {
		if (r >= '0' && r <= '9') || (r >= 'A' && r <= 'F') {
			continue
		}
		return false
	}
	return true
}

func planIdentity(plan Plan) string {
	copy := plan
	copy.PlanSHA256 = ""
	data, err := json.Marshal(copy)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])[:0] + upperHex(sum[:])
}

func upperHex(data []byte) string {
	encoded := make([]byte, hex.EncodedLen(len(data)))
	hex.Encode(encoded, data)
	for index := range encoded {
		if encoded[index] >= 'a' && encoded[index] <= 'f' {
			encoded[index] -= 'a' - 'A'
		}
	}
	return string(encoded)
}
