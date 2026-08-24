package loadorderplan

import (
	"fmt"
	"reflect"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/conflictsurface"
)

func BuildFromRaw(event135Raw, event136InputRaw, event136Raw, event137InputRaw, event137Raw, event138InputRaw, event138Raw, inputRaw []byte) (OutputDocument, error) {
	rebuilt138, err := conflictsurface.BuildFromRaw(event135Raw, event136InputRaw, event136Raw, event137InputRaw, event137Raw, event138InputRaw)
	if err != nil {
		return OutputDocument{}, fmt.Errorf("rebuild Event138: %w", err)
	}
	e138, err := decodeStrict[conflictsurface.OutputDocument](event138Raw, "Event138 conflict surface")
	if err != nil {
		return OutputDocument{}, err
	}
	if !reflect.DeepEqual(rebuilt138, e138.Value) {
		return OutputDocument{}, fmt.Errorf("Event138 document does not equal independent rebuild")
	}
	if err := validateEvent138Safety(e138.Value.Safety); err != nil {
		return OutputDocument{}, err
	}
	e138Input, err := decodeStrict[conflictsurface.InputDocument](event138InputRaw, "Event138 input document")
	if err != nil {
		return OutputDocument{}, err
	}
	in, err := decodeStrict[InputDocument](inputRaw, "Event139 input document")
	if err != nil {
		return OutputDocument{}, err
	}
	if in.Value.SchemaVersion != InputSchemaVersion {
		return OutputDocument{}, fmt.Errorf("unexpected Event139 input schema")
	}
	return buildPlanFromValidated(e138.Value, e138Input.Value, in.Value, e138.SHA256, e138Input.SHA256, in.SHA256)
}

func buildPlanFromValidated(surface conflictsurface.OutputDocument, surfaceInput conflictsurface.InputDocument, in InputDocument, event138DocumentSHA, event138InputSHA, inputSHA string) (OutputDocument, error) {
	plugins := map[string]conflictsurface.PluginSurface{}
	for _, p := range surfaceInput.PluginSurfaces {
		target := strings.ToLower(p.PluginTarget)
		if !validLoadablePluginTarget(target) || !validSHA(p.PluginContentSHA256) {
			return OutputDocument{}, fmt.Errorf("invalid Event138 plugin identity")
		}
		if _, exists := plugins[target]; exists {
			return OutputDocument{}, fmt.Errorf("duplicate plugin target across planned mods: %s", target)
		}
		plugins[target] = p
	}
	if len(plugins) > MaxPluginReviews || len(in.PluginReviews) > MaxPluginReviews {
		return OutputDocument{}, fmt.Errorf("plugin review count exceeds limit")
	}

	reviews := map[string]PluginReview{}
	for _, review := range in.PluginReviews {
		if !validLoadablePluginTarget(review.PluginTarget) || review.PluginTarget != strings.ToLower(review.PluginTarget) {
			return OutputDocument{}, fmt.Errorf("plugin review target must use canonical lowercase identity")
		}
		upstream, ok := plugins[review.PluginTarget]
		if !ok {
			return OutputDocument{}, fmt.Errorf("unexpected plugin review for %s", review.PluginTarget)
		}
		if review.ModID != upstream.ModID || review.PluginContentSHA256 != upstream.PluginContentSHA256 || !review.ReviewCompleted || !validSHA(review.ReviewSHA256) {
			return OutputDocument{}, fmt.Errorf("plugin review identity mismatch for %s", review.PluginTarget)
		}
		if _, exists := reviews[review.PluginTarget]; exists {
			return OutputDocument{}, fmt.Errorf("duplicate plugin review for %s", review.PluginTarget)
		}
		if err := validateConstraintList(review.PluginTarget, review.InternalMasters, plugins, "internal master"); err != nil {
			return OutputDocument{}, err
		}
		if err := validateConstraintList(review.PluginTarget, review.After, plugins, "after"); err != nil {
			return OutputDocument{}, err
		}
		if err := validateConstraintList(review.PluginTarget, review.Before, plugins, "before"); err != nil {
			return OutputDocument{}, err
		}
		reviews[review.PluginTarget] = review
	}
	if len(reviews) != len(plugins) {
		return OutputDocument{}, fmt.Errorf("plugin review coverage is incomplete")
	}

	edges := map[string]map[string]struct{}{}
	indegree := map[string]int{}
	edgeTotal := 0
	for target := range plugins {
		edges[target] = map[string]struct{}{}
		indegree[target] = 0
	}
	addEdge := func(from, to string) error {
		if from == to {
			return fmt.Errorf("self ordering constraint for %s", from)
		}
		if _, exists := edges[from][to]; exists {
			return nil
		}
		if edgeTotal >= MaxPluginConstraints {
			return fmt.Errorf("plugin constraint count exceeds limit")
		}
		edges[from][to] = struct{}{}
		indegree[to]++
		edgeTotal++
		return nil
	}
	for target, review := range reviews {
		for _, master := range review.InternalMasters {
			if err := addEdge(master, target); err != nil {
				return OutputDocument{}, err
			}
		}
		for _, after := range review.After {
			if err := addEdge(after, target); err != nil {
				return OutputDocument{}, err
			}
		}
		for _, before := range review.Before {
			if err := addEdge(target, before); err != nil {
				return OutputDocument{}, err
			}
		}
	}
	order, complete := topologicalOrder(edges, indegree)

	candidate := make([]PluginOrderItem, 0, len(order))
	for i, target := range order {
		review := reviews[target]
		candidate = append(candidate, PluginOrderItem{
			Position:            i,
			ModID:               review.ModID,
			PluginTarget:        target,
			PluginContentSHA256: review.PluginContentSHA256,
			InternalMasters:     append([]string(nil), review.InternalMasters...),
			After:               append([]string(nil), review.After...),
			Before:              append([]string(nil), review.Before...),
			ReviewSHA256:        review.ReviewSHA256,
		})
	}

	patches, err := buildPatchRequirements(surface.PluginRecordConflicts)
	if err != nil {
		return OutputDocument{}, err
	}
	blocked := map[string]map[string]struct{}{}
	for _, b := range surface.BlockedMods {
		for _, code := range b.Codes {
			if code == "plugin_record_conflict" {
				continue
			}
			addBlocked(blocked, b.ModID, code)
		}
	}
	global := append([]string(nil), surface.GlobalBlockers...)
	for _, conflict := range surface.AssetConflicts {
		if !conflict.Identical {
			global = append(global, "asset_conflict_unresolved")
			break
		}
	}
	if len(surface.Risks) > MaxAdvisories {
		return OutputDocument{}, fmt.Errorf("advisory count exceeds limit")
	}
	advisories := make([]Advisory, 0, len(surface.Risks))
	for _, risk := range surface.Risks {
		advisories = append(advisories, Advisory{ModID: risk.ModID, Target: risk.Target, Code: risk.Code})
		if risk.Code == "generator_output_unmaterialized" {
			global = append(global, "generator_output_unmaterialized")
		}
	}
	if !complete {
		global = append(global, "plugin_order_cycle")
	}
	global = sortedUnique(global)
	blockedOut := flattenBlocked(blocked)

	out := OutputDocument{
		SchemaVersion:                    OutputSchemaVersion,
		Event:                            139,
		ParentEvent:                      138,
		SourceEvent138DocumentSHA256:     event138DocumentSHA,
		SourceEvent138ConflictSurfaceSHA: surface.ConflictSurfaceSHA256,
		SourceEvent138InputSHA256:        event138InputSHA,
		InputDocumentSHA256:              inputSHA,
		CandidateOrder:                   candidate,
		PatchRequirements:                patches,
		Advisories:                       advisories,
		BlockedMods:                      blockedOut,
		GlobalBlockers:                   global,
		Counts: Counts{
			Plugins:           len(plugins),
			ConstraintEdges:   edgeCount(edges),
			PatchRequirements: len(patches),
			Advisories:        len(advisories),
			BlockedMods:       len(blockedOut),
			GlobalBlockers:    len(global),
		},
		CandidateOrderComplete:  complete && len(candidate) == len(plugins),
		LoadOrderPlanAdmissible: complete && len(candidate) == len(plugins) && len(patches) == 0 && len(blockedOut) == 0 && len(global) == 0,
		Safety: SafetyBoundary{
			DevelopmentOnly:                        true,
			PlanningOnly:                           true,
			ExactEvent138RebuildRequired:           true,
			ExactPluginReviewCoverageRequired:      true,
			DeterministicTopologicalOrderRequired:  true,
			CompletePatchRequirementSetRequired:    true,
			ConflictWinnerSelectionAuthorized:      false,
			PatchGenerationAuthorized:              false,
			GameMO2FilesystemReadAuthorized:        false,
			FilesystemWriteAuthorized:              false,
			ProviderCallsAuthorized:                false,
			NetworkCallsAuthorized:                 false,
			ProcessTerminationAuthorized:           false,
			InstallationAuthorized:                 false,
			FormalProfileWriteAuthorized:           false,
			MODActivationAuthorized:                false,
			LOOTExecutionAuthorized:                false,
			LoadOrderPlanningAuthorized:            true,
			LoadOrderApplyAuthorized:               false,
			RuntimeSupervisorIntegrationAuthorized: false,
			CloudAutomaticInvocation:               false,
			SourcePromotionToMainAuthorized:        false,
		},
	}
	sha, err := planSHA(out)
	if err != nil {
		return OutputDocument{}, err
	}
	out.LoadOrderPlanSHA256 = sha
	return out, nil
}

func validateConstraintList(target string, list []string, plugins map[string]conflictsurface.PluginSurface, label string) error {
	prev := ""
	for _, v := range list {
		if !validLoadablePluginTarget(v) || v != strings.ToLower(v) {
			return fmt.Errorf("%s reference for %s must use canonical lowercase identity", label, target)
		}
		if v == target {
			return fmt.Errorf("%s self-reference for %s", label, target)
		}
		if _, ok := plugins[v]; !ok {
			return fmt.Errorf("unknown %s reference %s for %s", label, v, target)
		}
		if prev != "" && v <= prev {
			return fmt.Errorf("%s references for %s must be strictly sorted and unique", label, target)
		}
		prev = v
	}
	return nil
}

func validLoadablePluginTarget(v string) bool {
	if v == "" || len(v) > 260 || v != strings.ToLower(v) || strings.ContainsAny(v, `/\\:`) || strings.TrimRight(v, ". ") != v {
		return false
	}
	for _, r := range v {
		if r < 0x20 || r > 0x7e || strings.ContainsRune(`<>:"|?*`, r) {
			return false
		}
	}
	base := v
	if dot := strings.IndexByte(base, '.'); dot >= 0 {
		base = base[:dot]
	}
	switch base {
	case "con", "prn", "aux", "nul", "com1", "com2", "com3", "com4", "com5", "com6", "com7", "com8", "com9", "lpt1", "lpt2", "lpt3", "lpt4", "lpt5", "lpt6", "lpt7", "lpt8", "lpt9":
		return false
	}
	return strings.HasSuffix(v, ".esm") || strings.HasSuffix(v, ".esp") || strings.HasSuffix(v, ".esl")
}

func topologicalOrder(edges map[string]map[string]struct{}, indegree map[string]int) ([]string, bool) {
	work := make(map[string]int, len(indegree))
	for k, v := range indegree {
		work[k] = v
	}
	ready := make([]string, 0)
	for k, v := range work {
		if v == 0 {
			ready = append(ready, k)
		}
	}
	sort.Strings(ready)
	order := make([]string, 0, len(work))
	for len(ready) > 0 {
		current := ready[0]
		ready = ready[1:]
		order = append(order, current)
		next := make([]string, 0, len(edges[current]))
		for to := range edges[current] {
			next = append(next, to)
		}
		sort.Strings(next)
		for _, to := range next {
			work[to]--
			if work[to] == 0 {
				ready = append(ready, to)
				sort.Strings(ready)
			}
		}
	}
	return order, len(order) == len(work)
}

func buildPatchRequirements(conflicts []conflictsurface.PluginConflict) ([]PatchRequirement, error) {
	out := make([]PatchRequirement, 0)
	for _, conflict := range conflicts {
		if conflict.Identical {
			continue
		}
		if len(out) >= MaxPatchRequirements {
			return nil, fmt.Errorf("patch requirement count exceeds limit")
		}
		plugins := make([]string, 0, len(conflict.Members))
		mods := make([]string, 0, len(conflict.Members))
		for _, member := range conflict.Members {
			plugins = append(plugins, member.PluginTarget)
			mods = append(mods, member.ModID)
		}
		plugins = sortedUnique(plugins)
		mods = sortedUnique(mods)
		conflictSHA, err := canonicalSHA(conflict)
		if err != nil {
			return nil, err
		}
		out = append(out, PatchRequirement{
			RecordKey:            conflict.RecordKey,
			SourceConflictSHA256: conflictSHA,
			MemberPlugins:        plugins,
			MemberMods:           mods,
			RequiredAction:       "reviewed_patch_required",
		})
	}
	sort.Slice(out, func(i, j int) bool { return out[i].RecordKey < out[j].RecordKey })
	return out, nil
}

func validateEvent138Safety(s conflictsurface.SafetyBoundary) error {
	if !s.DevelopmentOnly || !s.PlanningOnly || !s.ExactEvent137RebuildRequired || !s.ExactArchiveManifestCoverageRequired || !s.ExactPluginSurfaceCoverageRequired || !s.CaseInsensitiveAssetIdentityRequired || !s.PluginRecordConflictInventoryRequired || !s.PluginBudgetChecksRequired || !s.NativeAndScriptRiskInventoryRequired {
		return fmt.Errorf("Event138 required safety invariant is disabled")
	}
	if s.ConflictWinnerSelectionAuthorized || s.PatchGenerationAuthorized || s.GameMO2FilesystemReadAuthorized || s.FilesystemWriteAuthorized || s.ProviderCallsAuthorized || s.NetworkCallsAuthorized || s.ProcessTerminationAuthorized || s.InstallationAuthorized || s.FormalProfileWriteAuthorized || s.MODActivationAuthorized || s.LOOTExecutionAuthorized || s.LoadOrderPlanningAuthorized || s.LoadOrderApplyAuthorized || s.RuntimeSupervisorIntegrationAuthorized || s.CloudAutomaticInvocation || s.SourcePromotionToMainAuthorized {
		return fmt.Errorf("Event138 production safety boundary drifted open")
	}
	return nil
}

func planSHA(out OutputDocument) (string, error) {
	out.LoadOrderPlanSHA256 = ""
	return canonicalSHA(out)
}

func addBlocked(blocked map[string]map[string]struct{}, modID, code string) {
	if blocked[modID] == nil {
		blocked[modID] = map[string]struct{}{}
	}
	blocked[modID][code] = struct{}{}
}

func flattenBlocked(blocked map[string]map[string]struct{}) []BlockedMod {
	mods := make([]string, 0, len(blocked))
	for modID := range blocked {
		mods = append(mods, modID)
	}
	sort.Strings(mods)
	out := make([]BlockedMod, 0, len(mods))
	for _, modID := range mods {
		codes := make([]string, 0, len(blocked[modID]))
		for code := range blocked[modID] {
			codes = append(codes, code)
		}
		sort.Strings(codes)
		out = append(out, BlockedMod{ModID: modID, Codes: codes})
	}
	return out
}

func sortedUnique(in []string) []string {
	if len(in) == 0 {
		return []string{}
	}
	out := append([]string(nil), in...)
	sort.Strings(out)
	w := 1
	for i := 1; i < len(out); i++ {
		if out[i] == out[w-1] {
			continue
		}
		out[w] = out[i]
		w++
	}
	return out[:w]
}

func edgeCount(edges map[string]map[string]struct{}) int {
	total := 0
	for _, to := range edges {
		total += len(to)
	}
	return total
}
