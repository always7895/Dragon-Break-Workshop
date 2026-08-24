package modlifecycle

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"sort"
	"strings"
)

const (
	InputSchemaVersion    = "modops.mod-lifecycle-replacement-input.v1"
	DecisionSchemaVersion = "modops.mod-lifecycle-replacement-decision.v1"
)

const (
	RelationshipUpdateInPlace        = "UPDATE_IN_PLACE"
	RelationshipSupersedesVersion    = "SUPERSEDES_VERSION"
	RelationshipDirectSuccessor      = "DIRECT_SUCCESSOR"
	RelationshipMaintainedFork       = "MAINTAINED_FORK"
	RelationshipFullRewrite          = "FULL_REWRITE"
	RelationshipPartialReplacement   = "PARTIAL_REPLACEMENT"
	RelationshipCompatibilityReplace = "COMPATIBILITY_REPLACEMENT"
	RelationshipOptionalAlternative  = "OPTIONAL_ALTERNATIVE"
	RelationshipPatchOnly            = "PATCH_ONLY"
	RelationshipTranslationOverlay   = "TRANSLATION_OVERLAY"
	RelationshipRequiredLegacyBase   = "REQUIRED_LEGACY_BASE"
	RelationshipByteIdenticalRepack  = "BYTE_IDENTICAL_REPACK"
	RelationshipUnknownAmbiguous     = "UNKNOWN_OR_AMBIGUOUS"
)

const (
	DecisionKeepCurrent                   = "KEEP_CURRENT"
	DecisionUpdateCurrent                 = "UPDATE_CURRENT"
	DecisionReplaceFull                   = "REPLACE_FULL"
	DecisionReplacePartialWithCompanions  = "REPLACE_PARTIAL_WITH_COMPANIONS"
	DecisionRetainRequiredLegacy          = "RETAIN_REQUIRED_LEGACY"
	DecisionRetainUntilMigrationValidated = "RETAIN_UNTIL_MIGRATION_VALIDATED"
	DecisionDeprecateAfterCanaryPass      = "DEPRECATE_AFTER_CANARY_PASS"
	DecisionCleanupCandidateAfterFreeze   = "CLEANUP_CANDIDATE_AFTER_FREEZE"
	DecisionBlockReplacementAmbiguous     = "BLOCK_REPLACEMENT_AMBIGUOUS"
	DecisionBlockReplacementSaveRisk      = "BLOCK_REPLACEMENT_SAVE_RISK"
)

type ModState struct {
	ID                  string   `json:"id"`
	LineageID           string   `json:"lineage_id"`
	Version             string   `json:"version"`
	ContentSHA256       string   `json:"content_sha256"`
	RuntimeKey          string   `json:"runtime_key"`
	SKSEKey             string   `json:"skse_key,omitempty"`
	ABIKey              string   `json:"abi_key,omitempty"`
	MaintenanceState    string   `json:"maintenance_state"`
	MaintenanceEvidence string   `json:"maintenance_evidence_sha256"`
	Features            []string `json:"features"`
	Dependencies        []string `json:"dependencies,omitempty"`
	Patches             []string `json:"patches,omitempty"`
	Translations        []string `json:"translations,omitempty"`
	GeneratedOutputs    []string `json:"generated_outputs,omitempty"`
	MCMKeys             []string `json:"mcm_keys,omitempty"`
	SaveDataKinds       []string `json:"save_data_kinds,omitempty"`
}

type MigrationEvidence struct {
	ReviewedRemovedFeatures      []string `json:"reviewed_removed_features,omitempty"`
	DependencyClosureComplete    bool     `json:"dependency_closure_complete"`
	PatchCoverageComplete        bool     `json:"patch_coverage_complete"`
	TranslationCoverageComplete  bool     `json:"translation_coverage_complete"`
	GeneratedOutputsRegenerated  bool     `json:"generated_outputs_regenerated"`
	MCMMigrationComplete         bool     `json:"mcm_migration_complete"`
	RuntimeCompatibilityComplete bool     `json:"runtime_compatibility_complete"`
	RollbackPlanComplete         bool     `json:"rollback_plan_complete"`
	SaveCompatibility            string   `json:"save_compatibility"`
}

type Input struct {
	SchemaVersion string            `json:"schema_version"`
	Current       ModState          `json:"current"`
	Candidate     ModState          `json:"candidate"`
	Relationship  string            `json:"relationship"`
	Migration     MigrationEvidence `json:"migration"`
}

type Decision struct {
	SchemaVersion             string   `json:"schema_version"`
	State                     string   `json:"state"`
	MissingFeatures           []string `json:"missing_features,omitempty"`
	ReviewedRemovedFeatures   []string `json:"reviewed_removed_features,omitempty"`
	CurrentContentSHA256      string   `json:"current_content_sha256"`
	CandidateContentSHA256    string   `json:"candidate_content_sha256"`
	DecisionSHA256            string   `json:"decision_sha256"`
	ExecutionAuthorized       bool     `json:"execution_authorized"`
	DeletionAuthorized        bool     `json:"deletion_authorized"`
	ModActivationAuthorized   bool     `json:"mod_activation_authorized"`
	LoadOrderApplyAuthorized  bool     `json:"load_order_apply_authorized"`
	FormalProfileWriteAllowed bool     `json:"formal_profile_write_authorized"`
}

func Evaluate(input Input) (Decision, error) {
	if err := validateInput(input); err != nil {
		return Decision{}, err
	}
	missing := missingFeatures(input.Current.Features, input.Candidate.Features, input.Migration.ReviewedRemovedFeatures)
	state := decideState(input, missing)
	decision := Decision{
		SchemaVersion:             DecisionSchemaVersion,
		State:                     state,
		MissingFeatures:           missing,
		ReviewedRemovedFeatures:   append([]string(nil), input.Migration.ReviewedRemovedFeatures...),
		CurrentContentSHA256:      input.Current.ContentSHA256,
		CandidateContentSHA256:    input.Candidate.ContentSHA256,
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
	if len(input.Current.SaveDataKinds) > 0 && input.Migration.SaveCompatibility != "compatible" {
		return DecisionBlockReplacementSaveRisk
	}
	if len(missing) > 0 || input.Relationship == RelationshipPartialReplacement {
		return DecisionReplacePartialWithCompanions
	}
	if input.Relationship == RelationshipByteIdenticalRepack || input.Relationship == RelationshipOptionalAlternative || input.Relationship == RelationshipPatchOnly || input.Relationship == RelationshipTranslationOverlay {
		return DecisionKeepCurrent
	}
	if !migrationComplete(input) {
		return DecisionRetainUntilMigrationValidated
	}
	if input.Relationship == RelationshipUpdateInPlace || input.Relationship == RelationshipSupersedesVersion {
		return DecisionUpdateCurrent
	}
	switch input.Relationship {
	case RelationshipDirectSuccessor, RelationshipMaintainedFork, RelationshipFullRewrite, RelationshipCompatibilityReplace:
		return DecisionReplaceFull
	default:
		return DecisionBlockReplacementAmbiguous
	}
}

func migrationComplete(input Input) bool {
	migration := input.Migration
	if !migration.DependencyClosureComplete || !migration.PatchCoverageComplete || !migration.TranslationCoverageComplete || !migration.RuntimeCompatibilityComplete || !migration.RollbackPlanComplete {
		return false
	}
	if len(input.Current.GeneratedOutputs) > 0 && !migration.GeneratedOutputsRegenerated {
		return false
	}
	if len(input.Current.MCMKeys) > 0 && !migration.MCMMigrationComplete {
		return false
	}
	return true
}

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
	if input.Current.ID == input.Candidate.ID && input.Current.ContentSHA256 == input.Candidate.ContentSHA256 && input.Relationship != RelationshipByteIdenticalRepack {
		return errors.New("identical current/candidate content requires BYTE_IDENTICAL_REPACK relationship")
	}
	if !validRelationship(input.Relationship) {
		return fmt.Errorf("unsupported lifecycle relationship %q", input.Relationship)
	}
	if err := validateSortedUnique(input.Migration.ReviewedRemovedFeatures, "reviewed_removed_features"); err != nil {
		return err
	}
	switch input.Migration.SaveCompatibility {
	case "compatible", "incompatible", "unknown", "new_game_required", "not_applicable":
	default:
		return fmt.Errorf("unsupported save_compatibility %q", input.Migration.SaveCompatibility)
	}
	return nil
}

func validateModState(label string, state ModState) error {
	for field, value := range map[string]string{
		"id":                state.ID,
		"lineage_id":        state.LineageID,
		"version":           state.Version,
		"runtime_key":       state.RuntimeKey,
		"maintenance_state": state.MaintenanceState,
	} {
		if value == "" || strings.TrimSpace(value) != value {
			return fmt.Errorf("%s %s is empty or non-canonical", label, field)
		}
	}
	if !validSHA256(state.ContentSHA256) || !validSHA256(state.MaintenanceEvidence) {
		return fmt.Errorf("%s has invalid SHA-256 identity", label)
	}
	switch state.MaintenanceState {
	case "maintained", "stable_legacy", "deprecated", "unknown":
	default:
		return fmt.Errorf("%s has unsupported maintenance_state %q", label, state.MaintenanceState)
	}
	lists := map[string][]string{
		"features":          state.Features,
		"dependencies":      state.Dependencies,
		"patches":           state.Patches,
		"translations":      state.Translations,
		"generated_outputs": state.GeneratedOutputs,
		"mcm_keys":          state.MCMKeys,
		"save_data_kinds":   state.SaveDataKinds,
	}
	for listLabel, values := range lists {
		if err := validateSortedUnique(values, label+"."+listLabel); err != nil {
			return err
		}
	}
	return nil
}

func validRelationship(value string) bool {
	switch value {
	case RelationshipUpdateInPlace, RelationshipSupersedesVersion, RelationshipDirectSuccessor, RelationshipMaintainedFork, RelationshipFullRewrite, RelationshipPartialReplacement, RelationshipCompatibilityReplace, RelationshipOptionalAlternative, RelationshipPatchOnly, RelationshipTranslationOverlay, RelationshipRequiredLegacyBase, RelationshipByteIdenticalRepack, RelationshipUnknownAmbiguous:
		return true
	default:
		return false
	}
}

func validateSortedUnique(values []string, label string) error {
	previous := ""
	for index, value := range values {
		if value == "" || strings.TrimSpace(value) != value {
			return fmt.Errorf("%s contains an empty or non-canonical value", label)
		}
		if index > 0 && value <= previous {
			return fmt.Errorf("%s must be strictly sorted and unique", label)
		}
		previous = value
	}
	return nil
}

func missingFeatures(current, candidate, reviewedRemoved []string) []string {
	candidateSet := make(map[string]bool, len(candidate))
	for _, value := range candidate {
		candidateSet[value] = true
	}
	removedSet := make(map[string]bool, len(reviewedRemoved))
	for _, value := range reviewedRemoved {
		removedSet[value] = true
	}
	missing := make([]string, 0)
	for _, value := range current {
		if !candidateSet[value] && !removedSet[value] {
			missing = append(missing, value)
		}
	}
	sort.Strings(missing)
	return missing
}

func validSHA256(value string) bool {
	if len(value) != 64 || value != strings.ToUpper(value) {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func decisionIdentity(decision Decision) string {
	parts := []string{
		decision.SchemaVersion,
		decision.State,
		strings.Join(decision.MissingFeatures, ","),
		strings.Join(decision.ReviewedRemovedFeatures, ","),
		decision.CurrentContentSHA256,
		decision.CandidateContentSHA256,
		"execution=false",
		"deletion=false",
		"activation=false",
		"load_order_apply=false",
		"formal_profile_write=false",
	}
	sum := sha256.Sum256([]byte(strings.Join(parts, "\n")))
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
