package candidateintake

import (
	"errors"
	"fmt"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/nexusdiscovery"
)

const (
	SchemaVersion = "modops.event99-candidate-intake.v1"
	ProviderNexus = nexusdiscovery.ProviderNexusMods

	ReasonMissingEnrichment      = "missing reviewed enrichment"
	ReasonReviewIncomplete       = "enrichment review is incomplete"
	ReasonMissingName            = "candidate name is missing"
	ReasonLocalizationNotReady   = "player-visible text is not zh-TW ready"
	ReasonReferenceNotDiscovered = "dependency or conflict references a mod outside the discovery set"
	ReasonReferenceNotPromoted   = "dependency or conflict target is not promotable"
	ReasonDependencyCycle        = "dependency cycle prevents planner promotion"
)

type EnrichmentSet struct {
	SchemaVersion string       `json:"schema_version"`
	GameDomain    string       `json:"game_domain"`
	Records       []Enrichment `json:"records"`
}

type Enrichment struct {
	GameScopedID      int64   `json:"game_scoped_id"`
	Name              string  `json:"name,omitempty"`
	Category          string  `json:"category,omitempty"`
	Dependencies      []int64 `json:"dependencies,omitempty"`
	Conflicts         []int64 `json:"conflicts,omitempty"`
	QualityScore      int     `json:"quality_score"`
	VRAMBytes         uint64  `json:"vram_bytes"`
	RAMBytes          uint64  `json:"ram_bytes"`
	InstallBytes      uint64  `json:"install_bytes"`
	CPULoadWeight     int     `json:"cpu_load_weight"`
	PluginClass       string  `json:"plugin_class"`
	PlayerVisibleText bool    `json:"player_visible_text"`
	ZHTWReady         bool    `json:"zh_tw_ready"`
	ReviewComplete    bool    `json:"review_complete"`
}

type Result struct {
	SchemaVersion            string                 `json:"schema_version"`
	Provider                 string                 `json:"provider"`
	GameDomain               string                 `json:"game_domain"`
	Catalog                  modlistplanner.Catalog `json:"catalog"`
	Rejected                 []Rejected             `json:"rejected,omitempty"`
	CatalogReady             bool                   `json:"catalog_ready"`
	ProposalOnly             bool                   `json:"proposal_only"`
	DownloadAuthorized       bool                   `json:"mod_download_authorized"`
	FormalProfileWrite       bool                   `json:"formal_profile_write_authorized"`
	ModActivation            bool                   `json:"mod_activation_authorized"`
	LOOTApply                bool                   `json:"loot_apply_authorized"`
	LoadOrderApply           bool                   `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation bool                   `json:"cloud_automatic_invocation"`
}

type Rejected struct {
	GameScopedID int64  `json:"game_scoped_id"`
	Reason       string `json:"reason"`
}

type stagedCandidate struct {
	nexusID     int64
	candidate   modlistplanner.Candidate
	depIDs      []int64
	conflictIDs []int64
}

func Promote(discovery nexusdiscovery.Discovery, enrichmentSet EnrichmentSet) (Result, error) {
	if err := validateDiscovery(discovery); err != nil {
		return Result{}, err
	}
	if enrichmentSet.SchemaVersion != SchemaVersion {
		return Result{}, fmt.Errorf("unexpected enrichment schema %q", enrichmentSet.SchemaVersion)
	}
	if enrichmentSet.GameDomain != discovery.GameDomain {
		return Result{}, errors.New("enrichment game_domain does not match discovery")
	}

	discovered, discoveryNames, err := indexDiscovery(discovery)
	if err != nil {
		return Result{}, err
	}
	enrichments, err := indexEnrichments(enrichmentSet, discovered)
	if err != nil {
		return Result{}, err
	}

	staged := make(map[int64]stagedCandidate, len(discovered))
	reasons := make(map[int64]string)
	ids := sortedIDs(discovered)
	for _, id := range ids {
		enrichment, ok := enrichments[id]
		if !ok {
			reasons[id] = ReasonMissingEnrichment
			continue
		}
		if !enrichment.ReviewComplete {
			reasons[id] = ReasonReviewIncomplete
			continue
		}
		if enrichment.PlayerVisibleText && !enrichment.ZHTWReady {
			reasons[id] = ReasonLocalizationNotReady
			continue
		}
		name := strings.TrimSpace(enrichment.Name)
		if name == "" {
			name = strings.TrimSpace(discoveryNames[id])
		}
		if name == "" {
			reasons[id] = ReasonMissingName
			continue
		}
		if err := validateEnrichment(enrichment, discovered); err != nil {
			reasons[id] = err.Error()
			continue
		}
		staged[id] = stagedCandidate{
			nexusID: id,
			candidate: modlistplanner.Candidate{
				ID:                candidateID(discovery.GameDomain, id),
				Name:              name,
				Category:          strings.TrimSpace(enrichment.Category),
				QualityScore:      enrichment.QualityScore,
				VRAMBytes:         enrichment.VRAMBytes,
				RAMBytes:          enrichment.RAMBytes,
				InstallBytes:      enrichment.InstallBytes,
				CPULoadWeight:     enrichment.CPULoadWeight,
				PluginClass:       enrichment.PluginClass,
				PlayerVisibleText: enrichment.PlayerVisibleText,
				ZHTWReady:         enrichment.ZHTWReady,
			},
			depIDs:      append([]int64(nil), enrichment.Dependencies...),
			conflictIDs: append([]int64(nil), enrichment.Conflicts...),
		}
	}

	for id := range dependencyCycleNodes(staged) {
		delete(staged, id)
		reasons[id] = ReasonDependencyCycle
	}

	for changed := true; changed; {
		changed = false
		for _, id := range ids {
			entry, ok := staged[id]
			if !ok {
				continue
			}
			if referencesUnavailable(entry.depIDs, staged) || referencesUnavailable(entry.conflictIDs, staged) {
				delete(staged, id)
				reasons[id] = ReasonReferenceNotPromoted
				changed = true
			}
		}
	}

	catalog := modlistplanner.Catalog{SchemaVersion: modlistplanner.CatalogSchemaVersion, Candidates: []modlistplanner.Candidate{}}
	for _, id := range ids {
		entry, ok := staged[id]
		if !ok {
			continue
		}
		entry.candidate.Dependencies = referenceCandidateIDs(discovery.GameDomain, entry.depIDs)
		entry.candidate.Conflicts = referenceCandidateIDs(discovery.GameDomain, entry.conflictIDs)
		catalog.Candidates = append(catalog.Candidates, entry.candidate)
	}

	rejected := make([]Rejected, 0, len(reasons))
	for _, id := range ids {
		if reason, ok := reasons[id]; ok {
			rejected = append(rejected, Rejected{GameScopedID: id, Reason: reason})
		}
	}

	return Result{
		SchemaVersion:            SchemaVersion,
		Provider:                 ProviderNexus,
		GameDomain:               discovery.GameDomain,
		Catalog:                  catalog,
		Rejected:                 rejected,
		CatalogReady:             len(catalog.Candidates) > 0 && len(rejected) == 0,
		ProposalOnly:             true,
		DownloadAuthorized:       false,
		FormalProfileWrite:       false,
		ModActivation:            false,
		LOOTApply:                false,
		LoadOrderApply:           false,
		CloudAutomaticInvocation: false,
	}, nil
}

func validateDiscovery(discovery nexusdiscovery.Discovery) error {
	if discovery.SchemaVersion != nexusdiscovery.SchemaVersion {
		return fmt.Errorf("unexpected discovery schema %q", discovery.SchemaVersion)
	}
	if discovery.Provider != ProviderNexus {
		return fmt.Errorf("unsupported discovery provider %q", discovery.Provider)
	}
	if strings.TrimSpace(discovery.GameDomain) == "" {
		return errors.New("discovery game_domain is required")
	}
	if !discovery.ProposalOnly || discovery.DownloadAuthorized || discovery.FormalProfileWrite || discovery.ModActivation || discovery.LOOTApply || discovery.LoadOrderApply || discovery.CloudAutomaticInvocation {
		return errors.New("discovery safety boundary is open")
	}
	return nil
}

func indexDiscovery(discovery nexusdiscovery.Discovery) (map[int64]bool, map[int64]string, error) {
	ids := make(map[int64]bool, len(discovery.Mods))
	names := make(map[int64]string, len(discovery.Mods))
	for _, mod := range discovery.Mods {
		if mod.GameScopedID <= 0 {
			return nil, nil, errors.New("discovery contains an invalid game_scoped_id")
		}
		if ids[mod.GameScopedID] {
			return nil, nil, fmt.Errorf("discovery repeats game_scoped_id %d", mod.GameScopedID)
		}
		ids[mod.GameScopedID] = true
		names[mod.GameScopedID] = mod.Name
	}
	return ids, names, nil
}

func indexEnrichments(set EnrichmentSet, discovered map[int64]bool) (map[int64]Enrichment, error) {
	result := make(map[int64]Enrichment, len(set.Records))
	for _, record := range set.Records {
		if record.GameScopedID <= 0 {
			return nil, errors.New("enrichment contains an invalid game_scoped_id")
		}
		if !discovered[record.GameScopedID] {
			return nil, fmt.Errorf("enrichment references undiscovered game_scoped_id %d", record.GameScopedID)
		}
		if _, exists := result[record.GameScopedID]; exists {
			return nil, fmt.Errorf("enrichment repeats game_scoped_id %d", record.GameScopedID)
		}
		result[record.GameScopedID] = record
	}
	return result, nil
}

func validateEnrichment(enrichment Enrichment, discovered map[int64]bool) error {
	if enrichment.QualityScore < 0 || enrichment.QualityScore > 1000 {
		return errors.New("quality_score must be 0..1000")
	}
	if enrichment.CPULoadWeight < 0 {
		return errors.New("cpu_load_weight must be non-negative")
	}
	switch enrichment.PluginClass {
	case modlistplanner.PluginNone, modlistplanner.PluginFull, modlistplanner.PluginLight:
	default:
		return fmt.Errorf("invalid plugin_class %q", enrichment.PluginClass)
	}
	if err := validateRefs(enrichment.GameScopedID, enrichment.Dependencies, discovered); err != nil {
		return err
	}
	if err := validateRefs(enrichment.GameScopedID, enrichment.Conflicts, discovered); err != nil {
		return err
	}
	return nil
}

func validateRefs(owner int64, refs []int64, discovered map[int64]bool) error {
	seen := make(map[int64]bool, len(refs))
	for _, ref := range refs {
		if ref <= 0 || ref == owner || seen[ref] {
			return errors.New(ReasonReferenceNotDiscovered)
		}
		if !discovered[ref] {
			return errors.New(ReasonReferenceNotDiscovered)
		}
		seen[ref] = true
	}
	return nil
}

func dependencyCycleNodes(staged map[int64]stagedCandidate) map[int64]bool {
	const (
		unseen = iota
		visiting
		done
	)
	state := make(map[int64]int, len(staged))
	stack := make([]int64, 0, len(staged))
	stackIndex := make(map[int64]int, len(staged))
	cycles := make(map[int64]bool)
	var visit func(int64)
	visit = func(id int64) {
		switch state[id] {
		case visiting:
			start := stackIndex[id]
			for _, cycleID := range stack[start:] {
				cycles[cycleID] = true
			}
			return
		case done:
			return
		}
		state[id] = visiting
		stackIndex[id] = len(stack)
		stack = append(stack, id)
		deps := append([]int64(nil), staged[id].depIDs...)
		sort.Slice(deps, func(i, j int) bool { return deps[i] < deps[j] })
		for _, dep := range deps {
			if _, ok := staged[dep]; ok {
				visit(dep)
			}
		}
		stack = stack[:len(stack)-1]
		delete(stackIndex, id)
		state[id] = done
	}
	ids := make([]int64, 0, len(staged))
	for id := range staged {
		ids = append(ids, id)
	}
	sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })
	for _, id := range ids {
		if state[id] == unseen {
			visit(id)
		}
	}
	return cycles
}

func referencesUnavailable(refs []int64, staged map[int64]stagedCandidate) bool {
	for _, ref := range refs {
		if _, ok := staged[ref]; !ok {
			return true
		}
	}
	return false
}

func candidateID(gameDomain string, id int64) string {
	return fmt.Sprintf("nexus:%s:%d", gameDomain, id)
}

func referenceCandidateIDs(gameDomain string, ids []int64) []string {
	if len(ids) == 0 {
		return nil
	}
	copyIDs := append([]int64(nil), ids...)
	sort.Slice(copyIDs, func(i, j int) bool { return copyIDs[i] < copyIDs[j] })
	result := make([]string, 0, len(copyIDs))
	for _, id := range copyIDs {
		result = append(result, candidateID(gameDomain, id))
	}
	return result
}

func sortedIDs(values map[int64]bool) []int64 {
	ids := make([]int64, 0, len(values))
	for id := range values {
		ids = append(ids, id)
	}
	sort.Slice(ids, func(i, j int) bool { return ids[i] < ids[j] })
	return ids
}
