package modlifecycle

func Evaluate(input Input) (Decision, error) {
	if err := validateInput(input); err != nil {
		return Decision{}, err
	}
	missing := missingFeatures(input.Current.Features, input.Candidate.Features, input.Migration.ReviewedRemovedFeatures)
	state := decideState(input, missing)
	decision := Decision{
		SchemaVersion:             DecisionSchemaVersion,
		State:                     state,
		Relationship:              input.Relationship,
		MissingFeatures:           missing,
		ReviewedRemovedFeatures:   append([]string(nil), input.Migration.ReviewedRemovedFeatures...),
		CompanionIDs:              append([]string(nil), input.Migration.CompanionIDs...),
		CurrentContentSHA256:      input.Current.ContentSHA256,
		CandidateContentSHA256:    input.Candidate.ContentSHA256,
		InputSHA256:               inputIdentity(input),
		ExecutionAuthorized:       false,
		DeletionAuthorized:        false,
		ModActivationAuthorized:   false,
		LoadOrderApplyAuthorized:  false,
		FormalProfileWriteAllowed: false,
	}
	decision.DecisionSHA256 = decisionIdentity(decision)
	return decision, nil
}

func decideState(input Input, missing []string) string {
	if input.Relationship == RelationshipUnknownAmbiguous {
		return DecisionBlockReplacementAmbiguous
	}
	if input.Relationship == RelationshipRequiredLegacyBase {
		return DecisionRetainRequiredLegacy
	}
	if isNonReplacementCompanion(input.Relationship) {
		return DecisionKeepCurrent
	}
	if input.Migration.SaveCompatibility != "compatible" && input.Migration.SaveCompatibility != "not_applicable" {
		return DecisionBlockReplacementSaveRisk
	}
	if !input.Migration.MaintenanceEvidenceCurrent || input.Candidate.MaintenanceState == "deprecated" || input.Candidate.MaintenanceState == "unknown" {
		return DecisionRetainUntilMigrationValidated
	}
	if len(missing) > 0 || input.Relationship == RelationshipPartialReplacement {
		if !input.Migration.CompanionCoverageComplete || len(input.Migration.CompanionIDs) == 0 || !migrationComplete(input) {
			return DecisionRetainUntilMigrationValidated
		}
		return qualifiedLifecycleState(input, DecisionReplacePartialWithCompanions)
	}
	if !migrationComplete(input) {
		return DecisionRetainUntilMigrationValidated
	}
	if input.Relationship == RelationshipUpdateInPlace || input.Relationship == RelationshipSupersedesVersion {
		return qualifiedLifecycleState(input, DecisionUpdateCurrent)
	}
	switch input.Relationship {
	case RelationshipDirectSuccessor, RelationshipMaintainedFork, RelationshipFullRewrite, RelationshipCompatibilityReplace:
		return qualifiedLifecycleState(input, DecisionReplaceFull)
	default:
		return DecisionBlockReplacementAmbiguous
	}
}

func qualifiedLifecycleState(input Input, base string) string {
	migration := input.Migration
	if migration.CleanupEvidenceComplete && migration.ModsetFreezeQualified && migration.CanaryQualified && migration.RollbackQualified {
		return DecisionCleanupCandidateAfterFreeze
	}
	if migration.CanaryQualified && migration.RollbackQualified {
		return DecisionDeprecateAfterCanaryPass
	}
	return base
}

func isNonReplacementCompanion(relationship string) bool {
	switch relationship {
	case RelationshipByteIdenticalRepack, RelationshipOptionalAlternative, RelationshipPatchOnly, RelationshipTranslationOverlay:
		return true
	default:
		return false
	}
}

func migrationComplete(input Input) bool {
	migration := input.Migration
	if !migration.DependencyClosureComplete || !migration.PatchCoverageComplete || !migration.TranslationCoverageComplete || !migration.RuntimeCompatibilityComplete || !migration.RollbackPlanComplete {
		return false
	}
	if (len(input.Current.GeneratedOutputs) > 0 || len(input.Candidate.GeneratedOutputs) > 0) && !migration.GeneratedOutputsRegenerated {
		return false
	}
	if (len(input.Current.MCMKeys) > 0 || len(input.Candidate.MCMKeys) > 0) && !migration.MCMMigrationComplete {
		return false
	}
	if compatibilityKeysDiffer(input.Current, input.Candidate) && !validSHA256(migration.CompatibilityEvidenceSHA256) {
		return false
	}
	return true
}

func compatibilityKeysDiffer(current, candidate ModState) bool {
	return current.RuntimeKey != candidate.RuntimeKey || current.SKSEKey != candidate.SKSEKey || current.ABIKey != candidate.ABIKey
}
