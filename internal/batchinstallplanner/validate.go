package batchinstallplanner

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"regexp"
	"sort"
	"strings"
	"unicode"
)

var opaqueIDRE = regexp.MustCompile(`^[a-z][a-z0-9-]{2,63}$`)
var sha256RE = regexp.MustCompile(`^[0-9a-f]{64}$`)
var canonicalJSONKeyRE = regexp.MustCompile(`^[a-z][a-z0-9_]*$`)

var allowedTiers = map[string]int{
	TierFoundation: 0,
	TierRuntime:    1,
	TierFramework:  2,
	TierContent:    3,
	TierGameplay:   4,
	TierVisual:     5,
	TierPatch:      6,
	TierGenerated:  7,
}

var allowedEvent135BlockerCodes = map[string]struct{}{
	"missing_capability":                     {},
	"abi_constraint_unsatisfied":             {},
	"architecture_constraint_unsatisfied":    {},
	"runtime_channel_constraint_unsatisfied": {},
	"version_constraint_unsatisfied":         {},
	"dependency_unsatisfied":                 {},
}

type decodedDocument[T any] struct {
	Value  T
	SHA256 string
}

func decodeStrict[T any](raw []byte, label string) (decodedDocument[T], error) {
	if len(raw) == 0 {
		return decodedDocument[T]{}, fmt.Errorf("%s is empty", label)
	}
	if len(raw) > MaxControlDocumentBytes {
		return decodedDocument[T]{}, fmt.Errorf("%s exceeds byte limit", label)
	}
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		return decodedDocument[T]{}, fmt.Errorf("%s: %w", label, err)
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	var value T
	if err := dec.Decode(&value); err != nil {
		return decodedDocument[T]{}, fmt.Errorf("decode %s: %w", label, err)
	}
	var trailing any
	if err := dec.Decode(&trailing); err != io.EOF {
		if err == nil {
			return decodedDocument[T]{}, fmt.Errorf("%s contains trailing JSON", label)
		}
		return decodedDocument[T]{}, fmt.Errorf("decode trailing %s: %w", label, err)
	}
	h := sha256.Sum256(raw)
	return decodedDocument[T]{Value: value, SHA256: hex.EncodeToString(h[:])}, nil
}

func rejectDuplicateJSONKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if err := consumeJSONValue(dec); err != nil {
		return err
	}
	if _, err := dec.Token(); err != io.EOF {
		if err == nil {
			return errors.New("trailing JSON")
		}
		return err
	}
	return nil
}

func consumeJSONValue(dec *json.Decoder) error {
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	delim, ok := tok.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		seen := map[string]struct{}{}
		for dec.More() {
			keyToken, err := dec.Token()
			if err != nil {
				return err
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("object key is not a string")
			}
			if !canonicalJSONKeyRE.MatchString(key) {
				return fmt.Errorf("JSON object key %q must use canonical lowercase snake_case", key)
			}
			if _, exists := seen[key]; exists {
				return fmt.Errorf("duplicate JSON object key %q", key)
			}
			seen[key] = struct{}{}
			if err := consumeJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil {
			return err
		}
		if end != json.Delim('}') {
			return errors.New("object did not terminate correctly")
		}
	case '[':
		for dec.More() {
			if err := consumeJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil {
			return err
		}
		if end != json.Delim(']') {
			return errors.New("array did not terminate correctly")
		}
	default:
		return fmt.Errorf("unexpected JSON delimiter %q", delim)
	}
	return nil
}

func validateSHA(label, value string) error {
	if !sha256RE.MatchString(value) {
		return fmt.Errorf("%s must be lowercase SHA-256", label)
	}
	return nil
}

func validateOpaqueID(label, value string) error {
	if !opaqueIDRE.MatchString(value) || strings.Contains(value, "--") {
		return fmt.Errorf("%s must be a bounded opaque identifier", label)
	}
	return nil
}

func canonicalSHA(v any) (string, error) {
	b, err := json.Marshal(v)
	if err != nil {
		return "", err
	}
	h := sha256.Sum256(b)
	return hex.EncodeToString(h[:]), nil
}

func strictlySortedUnique(values []string) bool {
	for i := 1; i < len(values); i++ {
		if values[i-1] >= values[i] {
			return false
		}
	}
	return true
}

func validateEvent135(doc Event135Document) (map[string]Event135Requirement, error) {
	if doc.SchemaVersion != Event135Schema || doc.Event != 135 || doc.ParentEvent != 134 {
		return nil, errors.New("Event135 identity mismatch")
	}
	for label, value := range map[string]string{
		"Event135 source Event134 document": doc.SourceEvent134DocumentSHA256,
		"Event135 source Event134 index":    doc.SourceEvent134IndexSHA256,
		"Event135 input document":           doc.InputDocumentSHA256,
		"Event135 attestation":              doc.AttestationSHA256,
	} {
		if err := validateSHA(label, value); err != nil {
			return nil, err
		}
	}
	clone := doc
	clone.AttestationSHA256 = ""
	recomputed, err := canonicalSHA(clone)
	if err != nil {
		return nil, err
	}
	if recomputed != doc.AttestationSHA256 {
		return nil, errors.New("Event135 semantic attestation hash mismatch")
	}
	s := doc.Safety
	if !s.DevelopmentOnly || !s.ExactVersionAttestationRequired || !s.ExactABIAttestationRequired || !s.ExactEvidenceBindingRequired || s.NameRegexCapabilityInferenceAllowed || !s.CompleteBlockerSetRequired || !s.DependencyClosureRequired || s.FilesystemReadAuthorized || s.FilesystemWriteAuthorized || s.ProviderCallsAuthorized || s.NetworkCallsAuthorized || s.InstallationAuthorized || s.FormalProfileWriteAuthorized || s.MODActivationAuthorized || s.LOOTExecutionAuthorized || s.LoadOrderPlanningAuthorized || s.LoadOrderApplyAuthorized || s.RuntimeSupervisorIntegrationAuthorized || s.CloudAutomaticInvocation || s.SourcePromotionToMainAuthorized {
		return nil, errors.New("Event135 safety boundary is open or inconsistent")
	}
	if len(doc.Observations) > 4096 || len(doc.Requirements) > 4096 {
		return nil, errors.New("Event135 aggregate count exceeds limit")
	}
	for i, obs := range doc.Observations {
		if err := validateOpaqueID("Event135 observation id", obs.ID); err != nil {
			return nil, err
		}
		if i > 0 && doc.Observations[i-1].ID >= obs.ID {
			return nil, errors.New("Event135 observations must be strictly sorted and unique")
		}
		if err := validateSHA("Event135 observation evidence content", obs.EvidenceContentSHA256); err != nil {
			return nil, err
		}
		if !strictlySortedUnique(obs.Capabilities) {
			return nil, fmt.Errorf("Event135 observation %q capabilities are not strictly sorted and unique", obs.ID)
		}
	}
	byID := make(map[string]Event135Requirement, len(doc.Requirements))
	satisfied, blocked, blockers := 0, 0, 0
	for i, req := range doc.Requirements {
		if err := validateOpaqueID("Event135 requirement id", req.ID); err != nil {
			return nil, err
		}
		if i > 0 && doc.Requirements[i-1].ID >= req.ID {
			return nil, errors.New("Event135 requirements must be strictly sorted and unique")
		}
		if !strictlySortedUnique(req.DependsOn) || !strictlySortedUnique(req.MatchedObservationIDs) {
			return nil, fmt.Errorf("Event135 requirement %q dependency or match identities are not strictly sorted and unique", req.ID)
		}
		if req.Satisfied != (len(req.Blockers) == 0) {
			return nil, fmt.Errorf("Event135 requirement %q satisfaction/blocker drift", req.ID)
		}
		if req.Satisfied {
			satisfied++
		} else {
			blocked++
		}
		blockers += len(req.Blockers)
		if blockers > 65536 {
			return nil, errors.New("Event135 blocker aggregate exceeds limit")
		}
		for _, blocker := range req.Blockers {
			if blocker.RequirementID != req.ID {
				return nil, fmt.Errorf("Event135 blocker requirement identity mismatch for %q", req.ID)
			}
			if _, ok := allowedEvent135BlockerCodes[blocker.Code]; !ok {
				return nil, fmt.Errorf("Event135 requirement %q contains unsupported blocker code %q", req.ID, blocker.Code)
			}
			if blocker.Code == "dependency_unsatisfied" {
				if blocker.DependencyID == "" || blocker.ClauseID != "" {
					return nil, fmt.Errorf("Event135 requirement %q has malformed dependency blocker", req.ID)
				}
			} else if blocker.ClauseID == "" || blocker.DependencyID != "" {
				return nil, fmt.Errorf("Event135 requirement %q has malformed clause blocker", req.ID)
			}
		}
		byID[req.ID] = req
	}
	if doc.Counts.Observations != len(doc.Observations) || doc.Counts.Requirements != len(doc.Requirements) || doc.Counts.SatisfiedRequirements != satisfied || doc.Counts.BlockedRequirements != blocked || doc.Counts.Blockers != blockers {
		return nil, errors.New("Event135 aggregate count drift")
	}
	if doc.CompatibilityAdmissible != (blocked == 0) {
		return nil, errors.New("Event135 compatibility admissibility drift")
	}
	for _, req := range doc.Requirements {
		for _, dep := range req.DependsOn {
			if _, ok := byID[dep]; !ok {
				return nil, fmt.Errorf("Event135 requirement %q depends on unknown requirement %q", req.ID, dep)
			}
		}
		for _, blocker := range req.Blockers {
			if blocker.DependencyID != "" {
				dep, ok := byID[blocker.DependencyID]
				if !ok || dep.Satisfied {
					return nil, fmt.Errorf("Event135 requirement %q dependency blocker does not bind an unsatisfied dependency", req.ID)
				}
			}
		}
	}
	return byID, nil
}

func validateInput(input InputDocument, requirements map[string]Event135Requirement) error {
	if input.SchemaVersion != InputSchemaVersion {
		return errors.New("input schema version mismatch")
	}
	if input.MaxBatchMods < 1 || input.MaxBatchMods > 256 {
		return errors.New("max_batch_mods must be within 1..256")
	}
	if input.MaxReadOnlyParallel < 1 || input.MaxReadOnlyParallel > 32 {
		return errors.New("max_read_only_parallel must be within 1..32")
	}
	if len(input.Mods) == 0 || len(input.Mods) > 10000 {
		return errors.New("mod candidate count must be within bounds")
	}
	if len(input.ConflictReviews) > 10000 {
		return errors.New("conflict review count exceeds limit")
	}
	modIDs := make(map[string]struct{}, len(input.Mods))
	var totalBytes uint64
	totalPlacements := 0
	for _, mod := range input.Mods {
		if err := validateOpaqueID("mod id", mod.ID); err != nil {
			return err
		}
		if _, exists := modIDs[mod.ID]; exists {
			return fmt.Errorf("duplicate mod id %q", mod.ID)
		}
		modIDs[mod.ID] = struct{}{}
		if _, ok := allowedTiers[mod.Tier]; !ok {
			return fmt.Errorf("mod %q has unsupported tier %q", mod.ID, mod.Tier)
		}
		if mod.InstallMode != InstallModeStatic && mod.InstallMode != InstallModeFOMOD && mod.InstallMode != InstallModeGenerator {
			return fmt.Errorf("mod %q has unsupported install mode %q", mod.ID, mod.InstallMode)
		}
		if err := validateSHA("mod source identity", mod.SourceIdentitySHA256); err != nil {
			return err
		}
		if err := validateSHA("mod content identity", mod.ContentSHA256); err != nil {
			return err
		}
		if mod.SizeBytes == 0 || mod.SizeBytes > 128<<30 {
			return fmt.Errorf("mod %q size is outside bounds", mod.ID)
		}
		if mod.SizeBytes > math.MaxInt64 || totalBytes > math.MaxInt64-mod.SizeBytes {
			return errors.New("mod aggregate byte overflow")
		}
		totalBytes += mod.SizeBytes
		if len(mod.Dependencies) > 256 || !strictlySortedUnique(mod.Dependencies) {
			return fmt.Errorf("mod %q dependencies must be bounded, strictly sorted, and unique", mod.ID)
		}
		if len(mod.RequiredCapabilityRequirements) > 256 || !strictlySortedUnique(mod.RequiredCapabilityRequirements) {
			return fmt.Errorf("mod %q capability requirements must be bounded, strictly sorted, and unique", mod.ID)
		}
		for _, reqID := range mod.RequiredCapabilityRequirements {
			if _, ok := requirements[reqID]; !ok {
				return fmt.Errorf("mod %q references unknown Event135 requirement %q", mod.ID, reqID)
			}
		}
		if err := validateGate("localization", mod.ID, mod.LocalizationGate); err != nil {
			return err
		}
		if err := validateGate("runtime", mod.ID, mod.RuntimeGate); err != nil {
			return err
		}
		if len(mod.Placements) == 0 || len(mod.Placements) > 50000 {
			return fmt.Errorf("mod %q placement count must be within bounds", mod.ID)
		}
		totalPlacements += len(mod.Placements)
		if totalPlacements > 200000 {
			return errors.New("aggregate placement limit exceeded")
		}
		seenTargets := map[string]struct{}{}
		for _, placement := range mod.Placements {
			key, err := windowsTargetKey(placement.Target)
			if err != nil {
				return fmt.Errorf("mod %q target %q: %w", mod.ID, placement.Target, err)
			}
			if _, exists := seenTargets[key]; exists {
				return fmt.Errorf("mod %q contains a case-insensitive duplicate target %q", mod.ID, placement.Target)
			}
			seenTargets[key] = struct{}{}
			if err := validateSHA("placement source", placement.SourceSHA256); err != nil {
				return err
			}
			if err := validateSHA("placement effective", placement.EffectiveSHA256); err != nil {
				return err
			}
			switch placement.Normalization {
			case NormalizationIdentity:
				if placement.SourceSHA256 != placement.EffectiveSHA256 || placement.NormalizationDeltaSHA256 != "" {
					return fmt.Errorf("mod %q identity placement %q has normalization drift", mod.ID, placement.Target)
				}
			case NormalizationOverlayDelta:
				if placement.SourceSHA256 == placement.EffectiveSHA256 {
					return fmt.Errorf("mod %q overlay-delta placement %q does not change content", mod.ID, placement.Target)
				}
				if err := validateSHA("normalization delta", placement.NormalizationDeltaSHA256); err != nil {
					return err
				}
			default:
				return fmt.Errorf("mod %q target %q has unsupported normalization %q", mod.ID, placement.Target, placement.Normalization)
			}
		}
	}
	for _, mod := range input.Mods {
		for _, dep := range mod.Dependencies {
			if dep == mod.ID {
				return fmt.Errorf("mod %q depends on itself", mod.ID)
			}
			if _, ok := modIDs[dep]; !ok {
				return fmt.Errorf("mod %q depends on unknown mod %q", mod.ID, dep)
			}
		}
	}
	if err := rejectModCycles(input.Mods); err != nil {
		return err
	}
	reviewTargets := map[string]struct{}{}
	for _, review := range input.ConflictReviews {
		key, err := windowsTargetKey(review.Target)
		if err != nil {
			return fmt.Errorf("conflict review target %q: %w", review.Target, err)
		}
		if _, exists := reviewTargets[key]; exists {
			return fmt.Errorf("duplicate conflict review target %q", review.Target)
		}
		reviewTargets[key] = struct{}{}
		if !review.Complete {
			return fmt.Errorf("conflict review %q must be complete when present", review.Target)
		}
		if review.Decision != ConflictDecisionSelectWinner && review.Decision != ConflictDecisionBlockTarget {
			return fmt.Errorf("conflict review %q has unsupported decision %q", review.Target, review.Decision)
		}
		if err := validateSHA("conflict review identity", review.ReviewSHA256); err != nil {
			return err
		}
		if review.Decision == ConflictDecisionSelectWinner {
			if err := validateOpaqueID("conflict winner mod id", review.WinnerModID); err != nil {
				return err
			}
		} else if review.WinnerModID != "" {
			return fmt.Errorf("block-target review %q cannot name a winner", review.Target)
		}
	}
	return nil
}

func validateGate(kind, modID string, gate GateState) error {
	if gate.Verified {
		if err := validateSHA(kind+" gate evidence", gate.EvidenceSHA256); err != nil {
			return fmt.Errorf("mod %q: %w", modID, err)
		}
	} else if gate.EvidenceSHA256 != "" {
		return fmt.Errorf("mod %q %s gate carries evidence while unverified", modID, kind)
	}
	if !gate.Required && gate.Verified {
		return fmt.Errorf("mod %q %s gate cannot be verified when not required", modID, kind)
	}
	return nil
}

func rejectModCycles(mods []ModCandidate) error {
	deps := make(map[string][]string, len(mods))
	for _, mod := range mods {
		deps[mod.ID] = mod.Dependencies
	}
	state := map[string]uint8{}
	var visit func(string) error
	visit = func(id string) error {
		switch state[id] {
		case 1:
			return fmt.Errorf("mod dependency cycle contains %q", id)
		case 2:
			return nil
		}
		state[id] = 1
		for _, dep := range deps[id] {
			if err := visit(dep); err != nil {
				return err
			}
		}
		state[id] = 2
		return nil
	}
	ids := make([]string, 0, len(deps))
	for id := range deps {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	for _, id := range ids {
		if err := visit(id); err != nil {
			return err
		}
	}
	return nil
}

func windowsTargetKey(target string) (string, error) {
	if target == "" || len(target) > 1024 {
		return "", errors.New("target must be non-empty and bounded")
	}
	if strings.HasPrefix(target, "/") || strings.Contains(target, "\\") || strings.Contains(target, ":") || strings.Contains(target, "//") {
		return "", errors.New("target must be a logical Data-relative slash path")
	}
	parts := strings.Split(target, "/")
	keys := make([]string, 0, len(parts))
	for _, part := range parts {
		if err := validateWindowsComponent(part); err != nil {
			return "", err
		}
		keys = append(keys, strings.ToLower(part))
	}
	return strings.Join(keys, "/"), nil
}

func validateWindowsComponent(part string) error {
	if part == "" || part == "." || part == ".." || len(part) > 255 {
		return errors.New("target contains an empty, traversal, or oversized component")
	}
	if strings.HasSuffix(part, ".") || strings.HasSuffix(part, " ") {
		return errors.New("target component has trailing dot or space")
	}
	for _, r := range part {
		if r < 0x20 || strings.ContainsRune(`<>"/\\|?*`, r) {
			return errors.New("target component contains a Windows-invalid character")
		}
		if r > unicode.MaxASCII {
			lower := unicode.ToLower(r)
			for folded := unicode.SimpleFold(r); folded != r; folded = unicode.SimpleFold(folded) {
				if unicode.ToLower(folded) != lower {
					return errors.New("target component has an unstable Unicode case-fold identity")
				}
			}
		}
	}
	base := part
	if idx := strings.IndexRune(base, '.'); idx >= 0 {
		base = base[:idx]
	}
	if isReservedDeviceBase(strings.ToUpper(base)) {
		return errors.New("target component uses a reserved Windows device name")
	}
	return nil
}

func isReservedDeviceBase(base string) bool {
	switch base {
	case "CON", "PRN", "AUX", "NUL", "CLOCK$":
		return true
	}
	if len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && base[3] >= '1' && base[3] <= '9' {
		return true
	}
	if strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT") {
		suffix := strings.TrimPrefix(strings.TrimPrefix(base, "COM"), "LPT")
		return suffix == "¹" || suffix == "²" || suffix == "³"
	}
	return false
}
