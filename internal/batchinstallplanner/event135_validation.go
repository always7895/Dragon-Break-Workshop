package batchinstallplanner

import (
	"errors"
	"fmt"
	"regexp"
	"sort"
	"strconv"
	"strings"
)

var capabilityRE = regexp.MustCompile(`^[a-z][a-z0-9_.-]{2,95}$`)
var versionRE = regexp.MustCompile(`^[0-9]+(?:\.[0-9]+){0,3}$`)

var allowedEvent135Kinds = map[string]struct{}{
	"game_runtime":    {},
	"skse_runtime":    {},
	"address_library": {},
	"native_plugin":   {},
	"tool":            {},
}

var allowedEvent135Architectures = map[string]struct{}{
	"x86_64":         {},
	"not_applicable": {},
}

var allowedEvent135RuntimeChannels = map[string]struct{}{
	"se_1_5":  {},
	"ae_1_6":  {},
	"vr":      {},
	"tooling": {},
}

var allowedEvent135BlockerCodes = map[string]struct{}{
	"missing_capability":                     {},
	"abi_constraint_unsatisfied":             {},
	"architecture_constraint_unsatisfied":    {},
	"runtime_channel_constraint_unsatisfied": {},
	"version_constraint_unsatisfied":         {},
	"dependency_unsatisfied":                 {},
}

func validateEvent135Version(value string) error {
	if !versionRE.MatchString(value) {
		return fmt.Errorf("version %q must contain one to four numeric components", value)
	}
	for _, part := range strings.Split(value, ".") {
		if len(part) > 1 && part[0] == '0' {
			return fmt.Errorf("version component %q has a non-canonical leading zero", part)
		}
		if _, err := strconv.ParseUint(part, 10, 16); err != nil {
			return fmt.Errorf("version component %q is out of range", part)
		}
	}
	return nil
}

func validateEvent135Observation(obs Event135Observation) error {
	if err := validateOpaqueID("Event135 observation id", obs.ID); err != nil {
		return err
	}
	if _, ok := allowedEvent135Kinds[obs.Kind]; !ok {
		return fmt.Errorf("Event135 observation %q has unsupported kind %q", obs.ID, obs.Kind)
	}
	if err := validateEvent135Version(obs.Version); err != nil {
		return fmt.Errorf("Event135 observation %q: %w", obs.ID, err)
	}
	if _, ok := allowedEvent135Architectures[obs.Architecture]; !ok {
		return fmt.Errorf("Event135 observation %q has unsupported architecture %q", obs.ID, obs.Architecture)
	}
	if _, ok := allowedEvent135RuntimeChannels[obs.RuntimeChannel]; !ok {
		return fmt.Errorf("Event135 observation %q has unsupported runtime channel %q", obs.ID, obs.RuntimeChannel)
	}
	if obs.Kind == "tool" {
		if obs.RuntimeChannel != "tooling" {
			return fmt.Errorf("Event135 tool observation %q must use tooling runtime channel", obs.ID)
		}
	} else if obs.RuntimeChannel == "tooling" {
		return fmt.Errorf("Event135 non-tool observation %q cannot use tooling runtime channel", obs.ID)
	}
	if (obs.Kind == "game_runtime" || obs.Kind == "skse_runtime" || obs.Kind == "native_plugin") && obs.Architecture != "x86_64" {
		return fmt.Errorf("Event135 runtime/native observation %q must attest x86_64 architecture", obs.ID)
	}
	if obs.ABIKey != "" && !capabilityRE.MatchString(obs.ABIKey) {
		return fmt.Errorf("Event135 observation %q ABI key is invalid", obs.ID)
	}
	if (obs.Kind == "skse_runtime" || obs.Kind == "native_plugin") && obs.ABIKey == "" {
		return fmt.Errorf("Event135 observation %q must explicitly attest an ABI key", obs.ID)
	}
	if len(obs.Capabilities) == 0 || len(obs.Capabilities) > 256 || !strictlySortedUnique(obs.Capabilities) {
		return fmt.Errorf("Event135 observation %q capabilities must be non-empty, bounded, strictly sorted, and unique", obs.ID)
	}
	for _, capability := range obs.Capabilities {
		if !capabilityRE.MatchString(capability) {
			return fmt.Errorf("Event135 observation %q contains invalid capability %q", obs.ID, capability)
		}
	}
	if err := validateOpaqueID("Event135 evidence work product id", obs.EvidenceWorkProductID); err != nil {
		return err
	}
	return validateSHA("Event135 observation evidence content", obs.EvidenceContentSHA256)
}

func event135BlockerLess(a, b Event135Blocker) bool {
	if a.ClauseID != b.ClauseID {
		return a.ClauseID < b.ClauseID
	}
	if a.DependencyID != b.DependencyID {
		return a.DependencyID < b.DependencyID
	}
	return a.Code < b.Code
}

func rejectEvent135RequirementCycles(requirements []Event135Requirement) error {
	deps := make(map[string][]string, len(requirements))
	for _, req := range requirements {
		deps[req.ID] = req.DependsOn
	}
	state := map[string]uint8{}
	var visit func(string) error
	visit = func(id string) error {
		switch state[id] {
		case 1:
			return fmt.Errorf("Event135 requirement dependency cycle contains %q", id)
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
	observationIDs := make(map[string]struct{}, len(doc.Observations))
	for i, obs := range doc.Observations {
		if err := validateEvent135Observation(obs); err != nil {
			return nil, err
		}
		if i > 0 && doc.Observations[i-1].ID >= obs.ID {
			return nil, errors.New("Event135 observations must be strictly sorted and unique")
		}
		observationIDs[obs.ID] = struct{}{}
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
		for _, obsID := range req.MatchedObservationIDs {
			if _, ok := observationIDs[obsID]; !ok {
				return nil, fmt.Errorf("Event135 requirement %q references unknown matched observation %q", req.ID, obsID)
			}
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
		for j := 1; j < len(req.Blockers); j++ {
			if !event135BlockerLess(req.Blockers[j-1], req.Blockers[j]) {
				return nil, fmt.Errorf("Event135 requirement %q blockers must be strictly sorted and unique", req.ID)
			}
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
	if err := rejectEvent135RequirementCycles(doc.Requirements); err != nil {
		return nil, err
	}
	if doc.Counts.Observations != len(doc.Observations) || doc.Counts.Requirements != len(doc.Requirements) || doc.Counts.SatisfiedRequirements != satisfied || doc.Counts.BlockedRequirements != blocked || doc.Counts.Blockers != blockers {
		return nil, errors.New("Event135 aggregate count drift")
	}
	if doc.CompatibilityAdmissible != (blocked == 0) {
		return nil, errors.New("Event135 compatibility admissibility drift")
	}
	for _, req := range doc.Requirements {
		dependencyBlockers := map[string]int{}
		for _, blocker := range req.Blockers {
			if blocker.DependencyID != "" {
				dependencyBlockers[blocker.DependencyID]++
			}
		}
		for _, depID := range req.DependsOn {
			dep, ok := byID[depID]
			if !ok {
				return nil, fmt.Errorf("Event135 requirement %q depends on unknown requirement %q", req.ID, depID)
			}
			expected := 0
			if !dep.Satisfied {
				expected = 1
			}
			if dependencyBlockers[depID] != expected {
				return nil, fmt.Errorf("Event135 requirement %q dependency blocker coverage drift for %q", req.ID, depID)
			}
		}
		for depID := range dependencyBlockers {
			if _, ok := byID[depID]; !ok {
				return nil, fmt.Errorf("Event135 requirement %q dependency blocker references unknown requirement %q", req.ID, depID)
			}
		}
	}
	return byID, nil
}
