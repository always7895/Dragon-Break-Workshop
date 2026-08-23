package capabilityattestation

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"sort"
)

func BuildFromRaw(event134Raw, inputRaw []byte) (OutputDocument, error) {
	decodedIndex, err := decodeStrict[Event134IndexDocument](event134Raw, "Event134 index document")
	if err != nil {
		return OutputDocument{}, err
	}
	workProducts, err := validateEvent134(decodedIndex.Value)
	if err != nil {
		return OutputDocument{}, err
	}
	if err := validateEvent134FullConsistency(decodedIndex.Value); err != nil {
		return OutputDocument{}, err
	}
	if decodedIndex.Value.Safety.FilesystemReadAuthorized {
		return OutputDocument{}, errors.New("Event134 filesystem-read authorization is outside the validated safety boundary")
	}
	decodedInput, err := decodeStrict[InputDocument](inputRaw, "Event135 input document")
	if err != nil {
		return OutputDocument{}, err
	}
	if err := validateInput(decodedInput.Value, workProducts); err != nil {
		return OutputDocument{}, err
	}
	if err := validateABIInput(decodedInput.Value); err != nil {
		return OutputDocument{}, err
	}

	observations := append([]Observation(nil), decodedInput.Value.Observations...)
	sort.Slice(observations, func(i, j int) bool { return observations[i].ID < observations[j].ID })
	requirements := append([]Requirement(nil), decodedInput.Value.Requirements...)
	sort.Slice(requirements, func(i, j int) bool { return requirements[i].ID < requirements[j].ID })

	results, err := evaluateRequirements(observations, requirements)
	if err != nil {
		return OutputDocument{}, err
	}
	attested := make([]AttestedObservation, 0, len(observations))
	for _, obs := range observations {
		attested = append(attested, AttestedObservation(obs))
	}
	counts := Counts{Observations: len(attested), Requirements: len(results)}
	for _, result := range results {
		if result.Satisfied {
			counts.SatisfiedRequirements++
		} else {
			counts.BlockedRequirements++
		}
		counts.Blockers += len(result.Blockers)
		if counts.Blockers > 65536 {
			return OutputDocument{}, errors.New("aggregate blocker limit exceeded")
		}
	}
	out := OutputDocument{
		SchemaVersion:                OutputSchemaVersion,
		Event:                        135,
		ParentEvent:                  134,
		SourceEvent134DocumentSHA256: decodedIndex.SHA256,
		SourceEvent134IndexSHA256:    decodedIndex.Value.IndexSHA256,
		InputDocumentSHA256:          decodedInput.SHA256,
		Observations:                 attested,
		Requirements:                 results,
		Counts:                       counts,
		CompatibilityAdmissible:      counts.BlockedRequirements == 0,
		Safety: SafetyBoundary{
			DevelopmentOnly:                        true,
			ExactVersionAttestationRequired:        true,
			ExactABIAttestationRequired:            true,
			ExactEvidenceBindingRequired:           true,
			NameRegexCapabilityInferenceAllowed:    false,
			CompleteBlockerSetRequired:             true,
			DependencyClosureRequired:              true,
			FilesystemReadAuthorized:               false,
			FilesystemWriteAuthorized:              false,
			ProviderCallsAuthorized:                false,
			NetworkCallsAuthorized:                 false,
			InstallationAuthorized:                 false,
			FormalProfileWriteAuthorized:           false,
			MODActivationAuthorized:                false,
			LOOTExecutionAuthorized:                false,
			LoadOrderPlanningAuthorized:            false,
			LoadOrderApplyAuthorized:               false,
			RuntimeSupervisorIntegrationAuthorized: false,
			CloudAutomaticInvocation:               false,
			SourcePromotionToMainAuthorized:        false,
		},
	}
	sha, err := documentSHA(out)
	if err != nil {
		return OutputDocument{}, err
	}
	out.AttestationSHA256 = sha
	return out, nil
}

func evaluateRequirements(observations []Observation, requirements []Requirement) ([]RequirementResult, error) {
	byID := make(map[string]Requirement, len(requirements))
	for _, req := range requirements {
		byID[req.ID] = req
	}
	resultsByID := make(map[string]RequirementResult, len(requirements))
	visiting := map[string]bool{}
	var evaluate func(string) (RequirementResult, error)
	evaluate = func(id string) (RequirementResult, error) {
		if result, ok := resultsByID[id]; ok {
			return result, nil
		}
		if visiting[id] {
			return RequirementResult{}, errors.New("requirement dependency cycle reached during evaluation")
		}
		visiting[id] = true
		req := byID[id]
		result := RequirementResult{ID: req.ID, DependsOn: append([]string(nil), req.DependsOn...)}
		matchedSet := map[string]struct{}{}
		for _, clause := range req.Clauses {
			matched, blockers := evaluateClause(req.ID, clause, observations)
			for _, obsID := range matched {
				matchedSet[obsID] = struct{}{}
			}
			result.Blockers = append(result.Blockers, blockers...)
		}
		for _, dep := range req.DependsOn {
			depResult, err := evaluate(dep)
			if err != nil {
				return RequirementResult{}, err
			}
			if !depResult.Satisfied {
				result.Blockers = append(result.Blockers, Blocker{RequirementID: req.ID, DependencyID: dep, Code: "dependency_unsatisfied"})
			}
		}
		for obsID := range matchedSet {
			result.MatchedObservationIDs = append(result.MatchedObservationIDs, obsID)
		}
		sort.Strings(result.MatchedObservationIDs)
		sort.Slice(result.Blockers, func(i, j int) bool {
			a, b := result.Blockers[i], result.Blockers[j]
			if a.ClauseID != b.ClauseID {
				return a.ClauseID < b.ClauseID
			}
			if a.DependencyID != b.DependencyID {
				return a.DependencyID < b.DependencyID
			}
			return a.Code < b.Code
		})
		result.Satisfied = len(result.Blockers) == 0
		delete(visiting, id)
		resultsByID[id] = result
		return result, nil
	}
	ids := make([]string, 0, len(requirements))
	for _, req := range requirements {
		ids = append(ids, req.ID)
	}
	sort.Strings(ids)
	out := make([]RequirementResult, 0, len(ids))
	for _, id := range ids {
		result, err := evaluate(id)
		if err != nil {
			return nil, err
		}
		out = append(out, result)
	}
	return out, nil
}

func evaluateClause(requirementID string, clause RequirementClause, observations []Observation) ([]string, []Blocker) {
	base := make([]Observation, 0)
	for _, obs := range observations {
		if obs.Kind != clause.ProviderKind {
			continue
		}
		if stringInSorted(obs.Capabilities, clause.Capability) {
			base = append(base, obs)
		}
	}
	if len(base) == 0 {
		return nil, []Blocker{{RequirementID: requirementID, ClauseID: clause.ID, Code: "missing_capability"}}
	}

	matching := append([]Observation(nil), base...)
	var blockers []Blocker
	if clause.ABIKey != "" {
		filtered := filterObservations(matching, func(obs Observation) bool { return obs.ABIKey == clause.ABIKey })
		if len(filtered) == 0 {
			blockers = append(blockers, Blocker{RequirementID: requirementID, ClauseID: clause.ID, Code: "abi_constraint_unsatisfied"})
		} else {
			matching = filtered
		}
	}
	if clause.Architecture != "" {
		filtered := filterObservations(matching, func(obs Observation) bool { return obs.Architecture == clause.Architecture })
		if len(filtered) == 0 {
			blockers = append(blockers, Blocker{RequirementID: requirementID, ClauseID: clause.ID, Code: "architecture_constraint_unsatisfied"})
		} else {
			matching = filtered
		}
	}
	if clause.RuntimeChannel != "" && clause.RuntimeChannel != RuntimeAny {
		filtered := filterObservations(matching, func(obs Observation) bool { return obs.RuntimeChannel == clause.RuntimeChannel })
		if len(filtered) == 0 {
			blockers = append(blockers, Blocker{RequirementID: requirementID, ClauseID: clause.ID, Code: "runtime_channel_constraint_unsatisfied"})
		} else {
			matching = filtered
		}
	}
	if clause.ExactVersion != "" || clause.MinVersion != "" || clause.MaxVersion != "" {
		filtered := filterObservations(matching, func(obs Observation) bool { return versionSatisfies(obs.Version, clause) })
		if len(filtered) == 0 {
			blockers = append(blockers, Blocker{RequirementID: requirementID, ClauseID: clause.ID, Code: "version_constraint_unsatisfied"})
		} else {
			matching = filtered
		}
	}
	if len(blockers) > 0 {
		return nil, blockers
	}
	ids := make([]string, 0, len(matching))
	for _, obs := range matching {
		ids = append(ids, obs.ID)
	}
	sort.Strings(ids)
	return ids, nil
}

func filterObservations(values []Observation, keep func(Observation) bool) []Observation {
	out := make([]Observation, 0, len(values))
	for _, value := range values {
		if keep(value) {
			out = append(out, value)
		}
	}
	return out
}

func versionSatisfies(version string, clause RequirementClause) bool {
	v, _ := parseVersion(version)
	if clause.ExactVersion != "" {
		exact, _ := parseVersion(clause.ExactVersion)
		return compareVersion(v, exact) == 0
	}
	if clause.MinVersion != "" {
		minv, _ := parseVersion(clause.MinVersion)
		if compareVersion(v, minv) < 0 {
			return false
		}
	}
	if clause.MaxVersion != "" {
		maxv, _ := parseVersion(clause.MaxVersion)
		if compareVersion(v, maxv) > 0 {
			return false
		}
	}
	return true
}

func stringInSorted(values []string, target string) bool {
	i := sort.SearchStrings(values, target)
	return i < len(values) && values[i] == target
}

func documentSHA(v any) (string, error) {
	copy := v.(OutputDocument)
	copy.AttestationSHA256 = ""
	b, err := json.Marshal(copy)
	if err != nil {
		return "", err
	}
	h := sha256.Sum256(b)
	return hex.EncodeToString(h[:]), nil
}
