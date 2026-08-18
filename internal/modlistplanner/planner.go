package modlistplanner

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"math"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

const (
	CatalogSchemaVersion = "modops.modlist-candidate-catalog.v1"
	RequestSchemaVersion = "modops.modlist-plan-request.v1"
	ProposalSchemaVersion = "modops.modlist-plan-proposal.v1"

	ModeInitial   = "INITIAL"
	ModeUserScale = "USER_SCALE"

	PluginNone  = "none"
	PluginFull  = "full"
	PluginLight = "light"

	InitialEnabledModMin = 850
	InitialEnabledModMax = 1050
)

var ErrPlanInfeasible = errors.New("modlist plan is infeasible")

type Catalog struct {
	SchemaVersion string      `json:"schema_version"`
	Candidates    []Candidate `json:"candidates"`
}

type Candidate struct {
	ID                string   `json:"id"`
	Name              string   `json:"name"`
	Category          string   `json:"category,omitempty"`
	Dependencies      []string `json:"dependencies,omitempty"`
	Conflicts         []string `json:"conflicts,omitempty"`
	QualityScore      int      `json:"quality_score"`
	VRAMBytes         uint64   `json:"vram_bytes"`
	RAMBytes          uint64   `json:"ram_bytes"`
	InstallBytes      uint64   `json:"install_bytes"`
	CPULoadWeight     int      `json:"cpu_load_weight"`
	PluginClass       string   `json:"plugin_class"`
	PlayerVisibleText bool     `json:"player_visible_text"`
	ZHTWReady         bool     `json:"zh_tw_ready"`
}

type Request struct {
	SchemaVersion      string `json:"schema_version"`
	Mode               string `json:"mode"`
	TargetEnabledMods  int    `json:"target_enabled_mods,omitempty"`
	MinimumEnabledMods int    `json:"minimum_enabled_mods,omitempty"`
	FullPluginBudget   int    `json:"full_plugin_budget"`
	LightPluginBudget  int    `json:"light_plugin_budget"`
}

type Proposal struct {
	SchemaVersion       string         `json:"schema_version"`
	Mode                string         `json:"mode"`
	TargetEnabledMods   int            `json:"target_enabled_mods"`
	MinimumEnabledMods  int            `json:"minimum_enabled_mods"`
	EnabledModCount     int            `json:"enabled_mod_count"`
	FullPluginCount     int            `json:"full_plugin_count"`
	LightPluginCount    int            `json:"light_plugin_count"`
	CPUWeightBudget     int            `json:"cpu_load_weight_budget"`
	Selected            []SelectedMod  `json:"selected"`
	Totals              ResourceTotals `json:"resource_totals"`
	Blocked             []BlockedMod   `json:"blocked,omitempty"`
	HardwareProfileSHA  string         `json:"hardware_profile_sha256,omitempty"`
	CatalogSHA          string         `json:"catalog_sha256,omitempty"`
	RequestSHA          string         `json:"request_sha256,omitempty"`
	ProposalOnly        bool           `json:"proposal_only"`
	FormalProfileWrite  bool           `json:"formal_profile_write_authorized"`
	ModActivation       bool           `json:"mod_activation_authorized"`
	LOOTApply            bool           `json:"loot_apply_authorized"`
	LoadOrderApply       bool           `json:"load_order_apply_authorized"`
	CloudAutoInvocation bool           `json:"cloud_automatic_invocation"`
}

type SelectedMod struct {
	ID          string `json:"id"`
	Name        string `json:"name"`
	PluginClass string `json:"plugin_class"`
}

type BlockedMod struct {
	ID     string `json:"id"`
	Reason string `json:"reason"`
}

type ResourceTotals struct {
	VRAMBytes     uint64 `json:"vram_bytes"`
	RAMBytes      uint64 `json:"ram_bytes"`
	InstallBytes  uint64 `json:"install_bytes"`
	CPULoadWeight int    `json:"cpu_load_weight"`
}

type plannerState struct {
	selected map[string]bool
	totals   ResourceTotals
	full     int
	light    int
}

func Plan(profile hardwareprofile.Profile, catalog Catalog, request Request) (Proposal, error) {
	if err := hardwareprofile.EnsureValid(profile); err != nil {
		return Proposal{}, fmt.Errorf("hardware profile: %w", err)
	}
	candidates, err := validateCatalog(catalog)
	if err != nil {
		return Proposal{}, err
	}
	target, minimum, err := resolveRequest(request)
	if err != nil {
		return Proposal{}, err
	}

	state := plannerState{selected: make(map[string]bool, len(candidates))}
	blocked := make(map[string]string)
	ids := make([]string, 0, len(candidates))
	for id := range candidates {
		ids = append(ids, id)
	}
	sort.Slice(ids, func(i, j int) bool {
		a := candidates[ids[i]]
		b := candidates[ids[j]]
		sa := candidateScore(profile.Envelope, a)
		sb := candidateScore(profile.Envelope, b)
		if sa != sb {
			return sa > sb
		}
		if a.QualityScore != b.QualityScore {
			return a.QualityScore > b.QualityScore
		}
		return a.ID < b.ID
	})

	for _, id := range ids {
		if len(state.selected) >= target {
			break
		}
		if state.selected[id] {
			continue
		}
		closure, reason := dependencyClosure(id, candidates, state.selected)
		if reason != "" {
			blocked[id] = reason
			continue
		}
		if len(state.selected)+len(closure) > target {
			blocked[id] = "dependency closure would exceed requested enabled-mod target"
			continue
		}
		if reason = closureEligibilityReason(closure, candidates); reason != "" {
			blocked[id] = reason
			continue
		}
		if reason = conflictReason(closure, candidates, state.selected); reason != "" {
			blocked[id] = reason
			continue
		}
		if reason = resourceReason(closure, candidates, profile.Envelope, request, state); reason != "" {
			blocked[id] = reason
			continue
		}
		if err := addClosure(closure, candidates, &state); err != nil {
			return Proposal{}, err
		}
	}

	if len(state.selected) < minimum {
		return Proposal{}, fmt.Errorf("%w: selected %d mods, need at least %d (target %d)", ErrPlanInfeasible, len(state.selected), minimum, target)
	}
	if request.Mode == ModeUserScale && len(state.selected) != target {
		return Proposal{}, fmt.Errorf("%w: user scale requested %d enabled mods but only %d fit all fail-closed gates", ErrPlanInfeasible, target, len(state.selected))
	}

	selectedIDs := make([]string, 0, len(state.selected))
	for id := range state.selected {
		selectedIDs = append(selectedIDs, id)
	}
	sort.Strings(selectedIDs)
	selected := make([]SelectedMod, 0, len(selectedIDs))
	for _, id := range selectedIDs {
		candidate := candidates[id]
		selected = append(selected, SelectedMod{ID: id, Name: candidate.Name, PluginClass: candidate.PluginClass})
	}

	blockedIDs := make([]string, 0, len(blocked))
	for id := range blocked {
		blockedIDs = append(blockedIDs, id)
	}
	sort.Strings(blockedIDs)
	blockedMods := make([]BlockedMod, 0, len(blockedIDs))
	for _, id := range blockedIDs {
		blockedMods = append(blockedMods, BlockedMod{ID: id, Reason: blocked[id]})
	}

	return Proposal{
		SchemaVersion:       ProposalSchemaVersion,
		Mode:                request.Mode,
		TargetEnabledMods:   target,
		MinimumEnabledMods:  minimum,
		EnabledModCount:     len(state.selected),
		FullPluginCount:     state.full,
		LightPluginCount:    state.light,
		CPUWeightBudget:     cpuWeightBudget(profile.Envelope),
		Selected:            selected,
		Totals:              state.totals,
		Blocked:             blockedMods,
		ProposalOnly:        true,
		FormalProfileWrite:  false,
		ModActivation:       false,
		LOOTApply:            false,
		LoadOrderApply:       false,
		CloudAutoInvocation: false,
	}, nil
}

func validateCatalog(catalog Catalog) (map[string]Candidate, error) {
	if catalog.SchemaVersion != CatalogSchemaVersion {
		return nil, fmt.Errorf("unexpected catalog schema %q", catalog.SchemaVersion)
	}
	if len(catalog.Candidates) == 0 {
		return nil, errors.New("candidate catalog is empty")
	}
	byID := make(map[string]Candidate, len(catalog.Candidates))
	for index, candidate := range catalog.Candidates {
		candidate.ID = strings.TrimSpace(candidate.ID)
		candidate.Name = strings.TrimSpace(candidate.Name)
		if candidate.ID == "" || candidate.Name == "" {
			return nil, fmt.Errorf("candidate %d has empty id/name", index)
		}
		if _, exists := byID[candidate.ID]; exists {
			return nil, fmt.Errorf("duplicate candidate id %q", candidate.ID)
		}
		if candidate.QualityScore < 0 || candidate.QualityScore > 1000 {
			return nil, fmt.Errorf("candidate %q quality_score must be 0..1000", candidate.ID)
		}
		if candidate.CPULoadWeight < 0 {
			return nil, fmt.Errorf("candidate %q has negative cpu_load_weight", candidate.ID)
		}
		switch candidate.PluginClass {
		case PluginNone, PluginFull, PluginLight:
		default:
			return nil, fmt.Errorf("candidate %q has invalid plugin_class %q", candidate.ID, candidate.PluginClass)
		}
		if err := validateUniqueRefs(candidate.Dependencies, candidate.ID, "dependency"); err != nil {
			return nil, err
		}
		if err := validateUniqueRefs(candidate.Conflicts, candidate.ID, "conflict"); err != nil {
			return nil, err
		}
		byID[candidate.ID] = candidate
	}
	for id, candidate := range byID {
		for _, dep := range candidate.Dependencies {
			if _, ok := byID[dep]; !ok {
				return nil, fmt.Errorf("candidate %q references missing dependency %q", id, dep)
			}
		}
		for _, conflict := range candidate.Conflicts {
			if _, ok := byID[conflict]; !ok {
				return nil, fmt.Errorf("candidate %q references missing conflict %q", id, conflict)
			}
		}
	}
	if err := validateNoDependencyCycles(byID); err != nil {
		return nil, err
	}
	return byID, nil
}

func validateUniqueRefs(values []string, owner, label string) error {
	seen := make(map[string]bool, len(values))
	for _, value := range values {
		value = strings.TrimSpace(value)
		if value == "" || value == owner {
			return fmt.Errorf("candidate %q has invalid %s reference %q", owner, label, value)
		}
		if seen[value] {
			return fmt.Errorf("candidate %q repeats %s %q", owner, label, value)
		}
		seen[value] = true
	}
	return nil
}

func validateNoDependencyCycles(candidates map[string]Candidate) error {
	const (
		unseen = iota
		visiting
		done
	)
	state := make(map[string]int, len(candidates))
	var visit func(string) error
	visit = func(id string) error {
		switch state[id] {
		case visiting:
			return fmt.Errorf("dependency cycle includes %q", id)
		case done:
			return nil
		}
		state[id] = visiting
		deps := append([]string(nil), candidates[id].Dependencies...)
		sort.Strings(deps)
		for _, dep := range deps {
			if err := visit(dep); err != nil {
				return err
			}
		}
		state[id] = done
		return nil
	}
	ids := make([]string, 0, len(candidates))
	for id := range candidates {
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

func resolveRequest(request Request) (target, minimum int, err error) {
	if request.SchemaVersion != RequestSchemaVersion {
		return 0, 0, fmt.Errorf("unexpected request schema %q", request.SchemaVersion)
	}
	if request.FullPluginBudget < 0 || request.LightPluginBudget < 0 {
		return 0, 0, errors.New("plugin budgets must be non-negative")
	}
	switch request.Mode {
	case ModeInitial:
		if request.TargetEnabledMods != 0 || request.MinimumEnabledMods != 0 {
			return 0, 0, errors.New("INITIAL mode derives the 850-1050 range and does not accept manual count overrides")
		}
		return InitialEnabledModMax, InitialEnabledModMin, nil
	case ModeUserScale:
		if request.TargetEnabledMods <= 0 {
			return 0, 0, errors.New("USER_SCALE mode requires target_enabled_mods > 0")
		}
		minimum = request.MinimumEnabledMods
		if minimum == 0 {
			minimum = request.TargetEnabledMods
		}
		if minimum <= 0 || minimum > request.TargetEnabledMods {
			return 0, 0, errors.New("minimum_enabled_mods must be > 0 and <= target_enabled_mods")
		}
		return request.TargetEnabledMods, minimum, nil
	default:
		return 0, 0, fmt.Errorf("unsupported planning mode %q", request.Mode)
	}
}

func dependencyClosure(root string, candidates map[string]Candidate, selected map[string]bool) ([]string, string) {
	seen := make(map[string]bool)
	var ordered []string
	var visit func(string)
	visit = func(id string) {
		if selected[id] || seen[id] {
			return
		}
		seen[id] = true
		deps := append([]string(nil), candidates[id].Dependencies...)
		sort.Strings(deps)
		for _, dep := range deps {
			visit(dep)
		}
		ordered = append(ordered, id)
	}
	visit(root)
	return ordered, ""
}

func closureEligibilityReason(closure []string, candidates map[string]Candidate) string {
	for _, id := range closure {
		candidate := candidates[id]
		if candidate.PlayerVisibleText && !candidate.ZHTWReady {
			return fmt.Sprintf("candidate %q has player-visible text without zh-TW readiness", id)
		}
	}
	return ""
}

func conflictReason(closure []string, candidates map[string]Candidate, selected map[string]bool) string {
	inClosure := make(map[string]bool, len(closure))
	for _, id := range closure {
		inClosure[id] = true
	}
	for _, id := range closure {
		candidate := candidates[id]
		for _, conflict := range candidate.Conflicts {
			if selected[conflict] || inClosure[conflict] {
				return fmt.Sprintf("candidate %q conflicts with %q", id, conflict)
			}
		}
		for selectedID := range selected {
			for _, conflict := range candidates[selectedID].Conflicts {
				if conflict == id {
					return fmt.Sprintf("selected candidate %q conflicts with %q", selectedID, id)
				}
			}
		}
	}
	return ""
}

func resourceReason(closure []string, candidates map[string]Candidate, envelope hardwareprofile.PerformanceEnvelope, request Request, state plannerState) string {
	totals := state.totals
	full := state.full
	light := state.light
	for _, id := range closure {
		candidate := candidates[id]
		var ok bool
		if totals.VRAMBytes, ok = safeAdd(totals.VRAMBytes, candidate.VRAMBytes); !ok {
			return "VRAM accounting overflow"
		}
		if totals.RAMBytes, ok = safeAdd(totals.RAMBytes, candidate.RAMBytes); !ok {
			return "RAM accounting overflow"
		}
		if totals.InstallBytes, ok = safeAdd(totals.InstallBytes, candidate.InstallBytes); !ok {
			return "storage accounting overflow"
		}
		if candidate.CPULoadWeight > math.MaxInt-totals.CPULoadWeight {
			return "CPU load accounting overflow"
		}
		totals.CPULoadWeight += candidate.CPULoadWeight
		switch candidate.PluginClass {
		case PluginFull:
			full++
		case PluginLight:
			light++
		}
	}
	if totals.VRAMBytes > envelope.VRAMBudgetBytes {
		return "VRAM asset budget exceeded"
	}
	if totals.RAMBytes > envelope.RAMWorkingSetBytes {
		return "RAM working-set budget exceeded"
	}
	if totals.InstallBytes > envelope.StorageStagingBytes {
		return "storage staging budget exceeded"
	}
	if totals.CPULoadWeight > cpuWeightBudget(envelope) {
		return "CPU load budget exceeded"
	}
	if full > request.FullPluginBudget {
		return "full-plugin budget exceeded"
	}
	if light > request.LightPluginBudget {
		return "light-plugin budget exceeded"
	}
	return ""
}

func addClosure(closure []string, candidates map[string]Candidate, state *plannerState) error {
	for _, id := range closure {
		if state.selected[id] {
			continue
		}
		candidate := candidates[id]
		var ok bool
		if state.totals.VRAMBytes, ok = safeAdd(state.totals.VRAMBytes, candidate.VRAMBytes); !ok {
			return errors.New("VRAM accounting overflow")
		}
		if state.totals.RAMBytes, ok = safeAdd(state.totals.RAMBytes, candidate.RAMBytes); !ok {
			return errors.New("RAM accounting overflow")
		}
		if state.totals.InstallBytes, ok = safeAdd(state.totals.InstallBytes, candidate.InstallBytes); !ok {
			return errors.New("storage accounting overflow")
		}
		if candidate.CPULoadWeight > math.MaxInt-state.totals.CPULoadWeight {
			return errors.New("CPU load accounting overflow")
		}
		state.totals.CPULoadWeight += candidate.CPULoadWeight
		switch candidate.PluginClass {
		case PluginFull:
			state.full++
		case PluginLight:
			state.light++
		}
		state.selected[id] = true
	}
	return nil
}

func candidateScore(envelope hardwareprofile.PerformanceEnvelope, candidate Candidate) int64 {
	penalty := ratioBasisPoints(candidate.VRAMBytes, envelope.VRAMBudgetBytes) +
		ratioBasisPoints(candidate.RAMBytes, envelope.RAMWorkingSetBytes) +
		ratioBasisPoints(candidate.InstallBytes, envelope.StorageStagingBytes)
	workers := envelope.CPUWorkerBudget
	if workers < 1 {
		workers = 1
	}
	cpuPenalty := int64(candidate.CPULoadWeight) * 100 / int64(workers)
	if cpuPenalty > 1_000_000_000 {
		cpuPenalty = 1_000_000_000
	}
	return int64(candidate.QualityScore)*1_000_000 - penalty - cpuPenalty
}

func cpuWeightBudget(envelope hardwareprofile.PerformanceEnvelope) int {
	if envelope.CPUWorkerBudget <= 0 {
		return 0
	}
	if envelope.CPUWorkerBudget > math.MaxInt/1000 {
		return math.MaxInt
	}
	return envelope.CPUWorkerBudget * 1000
}

func ratioBasisPoints(value, budget uint64) int64 {
	if value == 0 {
		return 0
	}
	if budget == 0 {
		return 1_000_000_000
	}
	if value > math.MaxUint64/10_000 {
		q := value / budget
		if q > 100_000 {
			return 1_000_000_000
		}
		return int64(q * 10_000)
	}
	ratio := value * 10_000 / budget
	if ratio > 1_000_000_000 {
		return 1_000_000_000
	}
	return int64(ratio)
}

func safeAdd(a, b uint64) (uint64, bool) {
	if math.MaxUint64-a < b {
		return 0, false
	}
	return a + b, true
}

func BindInputHashes(proposal *Proposal, hardwareBytes, catalogBytes, requestBytes []byte) {
	proposal.HardwareProfileSHA = sha256Upper(hardwareBytes)
	proposal.CatalogSHA = sha256Upper(catalogBytes)
	proposal.RequestSHA = sha256Upper(requestBytes)
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
