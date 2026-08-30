package modlifecycle

import (
	"errors"
	"fmt"
)

func validateInput(input Input) error {
	if input.SchemaVersion != InputSchemaVersion {
		return fmt.Errorf("unexpected lifecycle input schema %q", input.SchemaVersion)
	}
	if err := validateModState("current", input.Current); err != nil {
		return err
	}
	if err := validateModState("candidate", input.Candidate); err != nil {
		return err
	}
	if !validRelationship(input.Relationship) {
		return fmt.Errorf("unsupported lifecycle relationship %q", input.Relationship)
	}
	if !validSHA256(input.Migration.ReviewSHA256) {
		return errors.New("migration review_sha256 is required")
	}
	optionalEvidence := []struct {
		name  string
		value string
	}{
		{name: "lineage_evidence_sha256", value: input.Migration.LineageEvidenceSHA256},
		{name: "version_evidence_sha256", value: input.Migration.VersionEvidenceSHA256},
		{name: "compatibility_evidence_sha256", value: input.Migration.CompatibilityEvidenceSHA256},
	}
	for _, field := range optionalEvidence {
		if field.value != "" && !validSHA256(field.value) {
			return fmt.Errorf("migration %s must be an uppercase SHA-256 identity when present", field.name)
		}
	}
	if input.Current.ContentSHA256 == input.Candidate.ContentSHA256 && input.Relationship != RelationshipByteIdenticalRepack {
		return errors.New("identical current/candidate content requires BYTE_IDENTICAL_REPACK relationship")
	}
	if input.Relationship == RelationshipByteIdenticalRepack {
		if input.Current.ContentSHA256 != input.Candidate.ContentSHA256 {
			return errors.New("BYTE_IDENTICAL_REPACK requires identical current/candidate content")
		}
		if input.Current.LineageID != input.Candidate.LineageID {
			return errors.New("BYTE_IDENTICAL_REPACK requires identical lineage identity")
		}
	}
	if input.Relationship == RelationshipUpdateInPlace || input.Relationship == RelationshipSupersedesVersion {
		if input.Current.LineageID != input.Candidate.LineageID {
			return errors.New("update/supersedes relationship requires identical lineage identity")
		}
		if !input.Migration.CandidateVersionVerifiedNewer || !validSHA256(input.Migration.VersionEvidenceSHA256) {
			return errors.New("update/supersedes relationship requires verified newer-version evidence")
		}
	}
	if requiresLineageEvidence(input.Relationship) && !validSHA256(input.Migration.LineageEvidenceSHA256) {
		return errors.New("replacement relationship requires lineage evidence")
	}
	if err := validateSortedUnique(input.Migration.ReviewedRemovedFeatures, "reviewed_removed_features"); err != nil {
		return err
	}
	if err := validateSortedUnique(input.Migration.CompanionIDs, "companion_ids"); err != nil {
		return err
	}
	if err := validateReviewedRemovedFeatures(input); err != nil {
		return err
	}
	if input.Migration.CompanionCoverageComplete && len(input.Migration.CompanionIDs) == 0 {
		return errors.New("companion coverage cannot be complete without companion_ids")
	}
	for _, companionID := range input.Migration.CompanionIDs {
		if companionID == input.Current.ID || companionID == input.Candidate.ID {
			return errors.New("companion_ids may not repeat current or candidate identity")
		}
	}
	if err := validateCompanionFeatureCoverage(input); err != nil {
		return err
	}
	switch input.Migration.SaveCompatibility {
	case "compatible", "incompatible", "unknown", "new_game_required", "not_applicable":
	default:
		return fmt.Errorf("unsupported save_compatibility %q", input.Migration.SaveCompatibility)
	}
	if len(input.Current.SaveDataKinds) > 0 && input.Migration.SaveCompatibility == "not_applicable" {
		return errors.New("save_compatibility cannot be not_applicable when current MOD has save data")
	}
	if err := validateQualificationEvidence(input.Migration); err != nil {
		return err
	}
	return nil
}

func validateCompanionFeatureCoverage(input Input) error {
	coverage := input.Migration.CompanionFeatureCoverage
	if !input.Migration.CompanionCoverageComplete {
		if len(coverage) != 0 {
			return errors.New("companion feature coverage cannot be present without a complete coverage claim")
		}
		return nil
	}

	missing := missingFeatures(input.Current.Features, input.Candidate.Features, input.Migration.ReviewedRemovedFeatures)
	if len(missing) == 0 {
		return errors.New("complete companion feature coverage requires at least one missing feature")
	}
	if len(coverage) != len(missing) {
		return fmt.Errorf("companion feature coverage count %d does not match missing feature count %d", len(coverage), len(missing))
	}

	companions := make(map[string]bool, len(input.Migration.CompanionIDs))
	usedCompanions := make(map[string]bool, len(input.Migration.CompanionIDs))
	for _, companionID := range input.Migration.CompanionIDs {
		companions[companionID] = true
	}
	for index, assignment := range coverage {
		if !validCanonicalIdentity(assignment.Feature) || !validCanonicalIdentity(assignment.CompanionID) {
			return fmt.Errorf("companion feature coverage entry %d is non-canonical", index)
		}
		if assignment.Feature != missing[index] {
			return fmt.Errorf("companion feature coverage must exactly and canonically cover missing feature %q", missing[index])
		}
		if !companions[assignment.CompanionID] {
			return fmt.Errorf("companion feature coverage for %q references unlisted companion %q", assignment.Feature, assignment.CompanionID)
		}
		usedCompanions[assignment.CompanionID] = true
	}
	for _, companionID := range input.Migration.CompanionIDs {
		if !usedCompanions[companionID] {
			return fmt.Errorf("companion %q is not bound to any missing feature", companionID)
		}
	}
	return nil
}

func requiresLineageEvidence(relationship string) bool {
	switch relationship {
	case RelationshipDirectSuccessor, RelationshipMaintainedFork, RelationshipFullRewrite, RelationshipPartialReplacement, RelationshipCompatibilityReplace:
		return true
	default:
		return false
	}
}

func validateQualificationEvidence(migration MigrationEvidence) error {
	if migration.CanaryQualified != (migration.CanaryEvidenceSHA256 != "") || (migration.CanaryEvidenceSHA256 != "" && !validSHA256(migration.CanaryEvidenceSHA256)) {
		return errors.New("canary qualification and evidence must be present together")
	}
	if migration.RollbackQualified != (migration.RollbackEvidenceSHA256 != "") || (migration.RollbackEvidenceSHA256 != "" && !validSHA256(migration.RollbackEvidenceSHA256)) {
		return errors.New("rollback qualification and evidence must be present together")
	}
	if migration.ModsetFreezeQualified != (migration.ModsetFreezeEvidenceSHA256 != "") || (migration.ModsetFreezeEvidenceSHA256 != "" && !validSHA256(migration.ModsetFreezeEvidenceSHA256)) {
		return errors.New("mod-set freeze qualification and evidence must be present together")
	}
	if migration.CleanupEvidenceComplete != (migration.CleanupEvidenceSHA256 != "") || (migration.CleanupEvidenceSHA256 != "" && !validSHA256(migration.CleanupEvidenceSHA256)) {
		return errors.New("cleanup qualification and evidence must be present together")
	}
	if migration.RollbackQualified {
		if !migration.CanaryQualified || !validSHA256(migration.RollbackEvidenceSHA256) {
			return errors.New("rollback qualification requires canary qualification and rollback evidence")
		}
	}
	if migration.ModsetFreezeQualified {
		if !migration.RollbackQualified || !validSHA256(migration.ModsetFreezeEvidenceSHA256) {
			return errors.New("mod-set freeze qualification requires rollback qualification and freeze evidence")
		}
	}
	if migration.CleanupEvidenceComplete {
		if !migration.ModsetFreezeQualified || !validSHA256(migration.CleanupEvidenceSHA256) {
			return errors.New("cleanup evidence requires mod-set freeze qualification and cleanup evidence identity")
		}
	}
	return nil
}

func validateReviewedRemovedFeatures(input Input) error {
	current := make(map[string]bool, len(input.Current.Features))
	candidate := make(map[string]bool, len(input.Candidate.Features))
	for _, feature := range input.Current.Features {
		current[feature] = true
	}
	for _, feature := range input.Candidate.Features {
		candidate[feature] = true
	}
	for _, feature := range input.Migration.ReviewedRemovedFeatures {
		if !current[feature] {
			return fmt.Errorf("reviewed removed feature %q is not present in current MOD", feature)
		}
		if candidate[feature] {
			return fmt.Errorf("reviewed removed feature %q is still present in candidate MOD", feature)
		}
	}
	return nil
}
