package conflictsurface

import (
	"fmt"
	"reflect"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/installcontractplanner"
)

type assetEntry struct {
	Target        string
	ModID         string
	SourceKind    string
	Container     string
	ContentSHA256 string
}

type expectedSource struct {
	ModID         string
	Target        string
	ContentSHA256 string
}

func BuildFromRaw(event135Raw, event136InputRaw, event136Raw, event137InputRaw, event137Raw, inputRaw []byte) (OutputDocument, error) {
	rebuilt137, err := installcontractplanner.BuildFromRaw(event135Raw, event136InputRaw, event136Raw, event137InputRaw)
	if err != nil {
		return OutputDocument{}, fmt.Errorf("rebuild Event137: %w", err)
	}
	e137, err := decodeStrict[installcontractplanner.OutputDocument](event137Raw, "Event137 contract document")
	if err != nil {
		return OutputDocument{}, err
	}
	if !reflect.DeepEqual(rebuilt137, e137.Value) {
		return OutputDocument{}, fmt.Errorf("Event137 document does not equal independent rebuild")
	}
	if !e137.Value.ContractSetAdmissible {
		return OutputDocument{}, fmt.Errorf("Event137 contract set is not admissible")
	}
	e136Input, err := decodeStrict[installcontractplanner.Event136InputDocument](event136InputRaw, "Event136 input document")
	if err != nil {
		return OutputDocument{}, err
	}
	e136, err := decodeStrict[installcontractplanner.Event136Document](event136Raw, "Event136 plan document")
	if err != nil {
		return OutputDocument{}, err
	}
	in, err := decodeStrict[InputDocument](inputRaw, "Event138 input document")
	if err != nil {
		return OutputDocument{}, err
	}
	if in.Value.SchemaVersion != InputSchemaVersion {
		return OutputDocument{}, fmt.Errorf("unexpected Event138 input schema")
	}

	planned := map[string]map[string]struct{}{}
	for _, batch := range e136.Value.Batches {
		for _, mod := range batch.Mods {
			if _, exists := planned[mod.ID]; exists {
				return OutputDocument{}, fmt.Errorf("duplicate planned mod %q", mod.ID)
			}
			suppressed := map[string]struct{}{}
			for _, target := range mod.SuppressedTargets {
				norm, err := normalizeRelativePath(target)
				if err != nil {
					return OutputDocument{}, fmt.Errorf("invalid suppressed target for %s: %w", mod.ID, err)
				}
				suppressed[norm] = struct{}{}
			}
			planned[mod.ID] = suppressed
		}
	}

	assets := []assetEntry{}
	expectedArchives := map[string]expectedSource{}
	expectedPlugins := map[string]expectedSource{}
	risks := []Risk{}

	addPlacement := func(modID, target, contentSHA string) error {
		if !validSHA(contentSHA) {
			return fmt.Errorf("invalid content SHA-256 for %s", modID)
		}
		norm, err := normalizeRelativePath(target)
		if err != nil {
			return fmt.Errorf("invalid placement target for %s: %w", modID, err)
		}
		if isArchiveTarget(norm) {
			key := modID + "\x00" + norm
			if _, exists := expectedArchives[key]; exists {
				return fmt.Errorf("duplicate archive placement for %s", modID)
			}
			expectedArchives[key] = expectedSource{ModID: modID, Target: norm, ContentSHA256: contentSHA}
			return nil
		}
		assets = append(assets, assetEntry{Target: norm, ModID: modID, SourceKind: SourceLoose, ContentSHA256: contentSHA})
		if isPluginTarget(norm) {
			key := modID + "\x00" + norm
			if _, exists := expectedPlugins[key]; exists {
				return fmt.Errorf("duplicate plugin placement for %s", modID)
			}
			expectedPlugins[key] = expectedSource{ModID: modID, Target: norm, ContentSHA256: contentSHA}
		}
		if code := riskCodeForTarget(norm); code != "" {
			risks = append(risks, Risk{ModID: modID, Target: norm, Code: code})
		}
		return nil
	}

	for _, mod := range e136Input.Value.Mods {
		suppressed, ok := planned[mod.ID]
		if !ok || mod.InstallMode != installcontractplanner.InstallModeStatic {
			continue
		}
		for _, placement := range mod.Placements {
			norm, err := normalizeRelativePath(placement.Target)
			if err != nil {
				return OutputDocument{}, fmt.Errorf("invalid Event136 placement for %s: %w", mod.ID, err)
			}
			if _, skip := suppressed[norm]; skip {
				continue
			}
			if err := addPlacement(mod.ID, placement.Target, placement.EffectiveSHA256); err != nil {
				return OutputDocument{}, err
			}
		}
	}
	for _, contract := range e137.Value.FOMODContracts {
		for _, placement := range contract.Placements {
			if err := addPlacement(contract.ModID, placement.Target, placement.ContentSHA256); err != nil {
				return OutputDocument{}, err
			}
		}
	}
	for _, contract := range e137.Value.GeneratorContracts {
		for _, scope := range contract.OutputScopes {
			norm, err := normalizeRelativePath(scope)
			if err != nil {
				return OutputDocument{}, fmt.Errorf("invalid generator output scope for %s: %w", contract.ModID, err)
			}
			risks = append(risks, Risk{ModID: contract.ModID, Target: norm, Code: "generator_output_unmaterialized"})
		}
	}

	archiveMembers := 0
	seenArchives := map[string]struct{}{}
	if len(in.Value.ArchiveManifests) > MaxArchiveManifests {
		return OutputDocument{}, fmt.Errorf("archive manifest count exceeds limit")
	}
	for _, manifest := range in.Value.ArchiveManifests {
		norm, err := normalizeRelativePath(manifest.ArchiveTarget)
		if err != nil || !isArchiveTarget(norm) {
			return OutputDocument{}, fmt.Errorf("invalid archive target for %s", manifest.ModID)
		}
		key := manifest.ModID + "\x00" + norm
		expected, ok := expectedArchives[key]
		if !ok {
			return OutputDocument{}, fmt.Errorf("unexpected archive manifest for %s", manifest.ModID)
		}
		if _, exists := seenArchives[key]; exists {
			return OutputDocument{}, fmt.Errorf("duplicate archive manifest for %s", manifest.ModID)
		}
		seenArchives[key] = struct{}{}
		if manifest.ArchiveContentSHA256 != expected.ContentSHA256 || !validSHA(manifest.ReviewSHA256) {
			return OutputDocument{}, fmt.Errorf("archive manifest identity mismatch for %s", manifest.ModID)
		}
		seenMembers := map[string]struct{}{}
		for _, member := range manifest.Members {
			archiveMembers++
			if archiveMembers > MaxArchiveMembers {
				return OutputDocument{}, fmt.Errorf("archive member count exceeds limit")
			}
			memberNorm, err := normalizeRelativePath(member.Path)
			if err != nil || !validSHA(member.ContentSHA256) {
				return OutputDocument{}, fmt.Errorf("invalid archive member for %s", manifest.ModID)
			}
			if _, exists := seenMembers[memberNorm]; exists {
				return OutputDocument{}, fmt.Errorf("duplicate archive member path for %s", manifest.ModID)
			}
			seenMembers[memberNorm] = struct{}{}
			assets = append(assets, assetEntry{Target: memberNorm, ModID: manifest.ModID, SourceKind: SourceArchive, Container: norm, ContentSHA256: member.ContentSHA256})
			if code := riskCodeForTarget(memberNorm); code != "" {
				risks = append(risks, Risk{ModID: manifest.ModID, Target: memberNorm, Code: code})
			}
		}
	}
	if len(seenArchives) != len(expectedArchives) {
		return OutputDocument{}, fmt.Errorf("archive manifest coverage is incomplete")
	}

	blocked := map[string]map[string]struct{}{}
	recordMembers := map[string][]PluginRecordMember{}
	seenPlugins := map[string]struct{}{}
	pluginRecords := 0
	fullPlugins := 0
	lightPlugins := 0
	if len(in.Value.PluginSurfaces) > MaxPluginSurfaces {
		return OutputDocument{}, fmt.Errorf("plugin surface count exceeds limit")
	}
	for _, surface := range in.Value.PluginSurfaces {
		norm, err := normalizeRelativePath(surface.PluginTarget)
		if err != nil || !isPluginTarget(norm) {
			return OutputDocument{}, fmt.Errorf("invalid plugin target for %s", surface.ModID)
		}
		key := surface.ModID + "\x00" + norm
		expected, ok := expectedPlugins[key]
		if !ok {
			return OutputDocument{}, fmt.Errorf("unexpected plugin surface for %s", surface.ModID)
		}
		if _, exists := seenPlugins[key]; exists {
			return OutputDocument{}, fmt.Errorf("duplicate plugin surface for %s", surface.ModID)
		}
		seenPlugins[key] = struct{}{}
		if surface.PluginContentSHA256 != expected.ContentSHA256 || !validSHA(surface.ReviewSHA256) {
			return OutputDocument{}, fmt.Errorf("plugin surface identity mismatch for %s", surface.ModID)
		}
		if surface.NewRecordCount < 0 || surface.ITMCount < 0 || surface.UDRCount < 0 || surface.DeletedNavmeshCount < 0 {
			return OutputDocument{}, fmt.Errorf("negative plugin count for %s", surface.ModID)
		}
		if surface.LightPlugin {
			lightPlugins++
			if surface.NewRecordCount > MaxLightPluginRecords {
				addBlocker(blocked, surface.ModID, "light_plugin_record_budget_exceeded")
			}
		} else {
			fullPlugins++
		}
		if surface.ITMCount > 0 {
			risks = append(risks, Risk{ModID: surface.ModID, Target: norm, Code: "itm_records_present"})
		}
		if surface.UDRCount > 0 {
			risks = append(risks, Risk{ModID: surface.ModID, Target: norm, Code: "udr_records_present"})
			addBlocker(blocked, surface.ModID, "udr_records_present")
		}
		if surface.DeletedNavmeshCount > 0 {
			risks = append(risks, Risk{ModID: surface.ModID, Target: norm, Code: "deleted_navmesh_present"})
			addBlocker(blocked, surface.ModID, "deleted_navmesh_present")
		}
		seenRecords := map[string]struct{}{}
		for _, record := range surface.Records {
			pluginRecords++
			if pluginRecords > MaxPluginRecords {
				return OutputDocument{}, fmt.Errorf("plugin record count exceeds limit")
			}
			if len(record.Key) > MaxRecordKeyBytes || !recordKeyRE.MatchString(record.Key) || record.Key != strings.ToLower(record.Key) || !validSHA(record.RecordSHA256) {
				return OutputDocument{}, fmt.Errorf("invalid plugin record identity for %s", surface.ModID)
			}
			if _, exists := seenRecords[record.Key]; exists {
				return OutputDocument{}, fmt.Errorf("duplicate plugin record key for %s", surface.ModID)
			}
			seenRecords[record.Key] = struct{}{}
			if record.Deleted && record.Navmesh {
				risks = append(risks, Risk{ModID: surface.ModID, Target: norm, Code: "deleted_navmesh_present"})
				addBlocker(blocked, surface.ModID, "deleted_navmesh_present")
			}
			recordMembers[record.Key] = append(recordMembers[record.Key], PluginRecordMember{ModID: surface.ModID, PluginTarget: norm, RecordSHA256: record.RecordSHA256, Deleted: record.Deleted, Navmesh: record.Navmesh})
		}
	}
	if len(seenPlugins) != len(expectedPlugins) {
		return OutputDocument{}, fmt.Errorf("plugin surface coverage is incomplete")
	}

	globalBlockers := []string{}
	if fullPlugins > MaxFullPlugins {
		globalBlockers = append(globalBlockers, "full_plugin_budget_exceeded")
	}
	if lightPlugins > MaxLightPlugins {
		globalBlockers = append(globalBlockers, "light_plugin_budget_exceeded")
	}

	assetGroups := map[string][]AssetMember{}
	for _, entry := range assets {
		assetGroups[entry.Target] = append(assetGroups[entry.Target], AssetMember{ModID: entry.ModID, SourceKind: entry.SourceKind, Container: entry.Container, ContentSHA256: entry.ContentSHA256})
	}
	assetConflicts := []AssetConflict{}
	differingAssets := 0
	for target, members := range assetGroups {
		if len(members) < 2 {
			continue
		}
		sort.Slice(members, func(i, j int) bool {
			if members[i].ModID != members[j].ModID {
				return members[i].ModID < members[j].ModID
			}
			if members[i].SourceKind != members[j].SourceKind {
				return members[i].SourceKind < members[j].SourceKind
			}
			if members[i].Container != members[j].Container {
				return members[i].Container < members[j].Container
			}
			return members[i].ContentSHA256 < members[j].ContentSHA256
		})
		identical := true
		for i := 1; i < len(members); i++ {
			if members[i].ContentSHA256 != members[0].ContentSHA256 {
				identical = false
				break
			}
		}
		class := assetConflictClass(members)
		assetConflicts = append(assetConflicts, AssetConflict{Target: target, Class: class, Identical: identical, Members: members})
		if !identical {
			differingAssets++
			for _, member := range members {
				addBlocker(blocked, member.ModID, "asset_content_conflict")
			}
		}
	}
	sort.Slice(assetConflicts, func(i, j int) bool { return assetConflicts[i].Target < assetConflicts[j].Target })

	pluginConflicts := []PluginConflict{}
	differingPlugin := 0
	for recordKey, members := range recordMembers {
		if len(members) < 2 {
			continue
		}
		sort.Slice(members, func(i, j int) bool {
			if members[i].ModID != members[j].ModID {
				return members[i].ModID < members[j].ModID
			}
			return members[i].PluginTarget < members[j].PluginTarget
		})
		identical := true
		for i := 1; i < len(members); i++ {
			if members[i].RecordSHA256 != members[0].RecordSHA256 {
				identical = false
				break
			}
		}
		pluginConflicts = append(pluginConflicts, PluginConflict{RecordKey: recordKey, Identical: identical, Members: members})
		if !identical {
			differingPlugin++
			for _, member := range members {
				addBlocker(blocked, member.ModID, "plugin_record_conflict")
			}
		}
	}
	sort.Slice(pluginConflicts, func(i, j int) bool { return pluginConflicts[i].RecordKey < pluginConflicts[j].RecordKey })

	sort.Slice(risks, func(i, j int) bool {
		if risks[i].ModID != risks[j].ModID {
			return risks[i].ModID < risks[j].ModID
		}
		if risks[i].Target != risks[j].Target {
			return risks[i].Target < risks[j].Target
		}
		return risks[i].Code < risks[j].Code
	})
	risks = dedupeRisks(risks)
	blockedOut := flattenBlocked(blocked)
	sort.Strings(globalBlockers)

	looseAssets := 0
	for _, entry := range assets {
		if entry.SourceKind == SourceLoose {
			looseAssets++
		}
	}
	out := OutputDocument{
		SchemaVersion:                   OutputSchemaVersion,
		Event:                           138,
		ParentEvent:                     137,
		SourceEvent137DocumentSHA256:    e137.SHA256,
		SourceEvent137ContractSetSHA256: e137.Value.ContractSetSHA256,
		InputDocumentSHA256:             in.SHA256,
		AssetConflicts:                  assetConflicts,
		PluginRecordConflicts:           pluginConflicts,
		Risks:                           risks,
		BlockedMods:                     blockedOut,
		GlobalBlockers:                  globalBlockers,
		Counts: Counts{
			LooseAssets:              looseAssets,
			ArchiveContainers:        len(expectedArchives),
			ArchiveMembers:           archiveMembers,
			PluginFiles:              len(expectedPlugins),
			PluginRecords:            pluginRecords,
			AssetConflicts:           len(assetConflicts),
			DifferingAssetConflicts:  differingAssets,
			PluginRecordConflicts:    len(pluginConflicts),
			DifferingPluginConflicts: differingPlugin,
			FullPlugins:              fullPlugins,
			LightPlugins:             lightPlugins,
			Risks:                    len(risks),
			BlockedMods:              len(blockedOut),
		},
		ConflictSurfaceAdmissible: differingAssets == 0 && differingPlugin == 0 && len(blockedOut) == 0 && len(globalBlockers) == 0,
		Safety: SafetyBoundary{
			DevelopmentOnly:                        true,
			PlanningOnly:                           true,
			ExactEvent137RebuildRequired:           true,
			ExactArchiveManifestCoverageRequired:   true,
			ExactPluginSurfaceCoverageRequired:     true,
			CaseInsensitiveAssetIdentityRequired:   true,
			PluginRecordConflictInventoryRequired:  true,
			PluginBudgetChecksRequired:             true,
			NativeAndScriptRiskInventoryRequired:   true,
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
			LoadOrderPlanningAuthorized:            false,
			LoadOrderApplyAuthorized:               false,
			RuntimeSupervisorIntegrationAuthorized: false,
			CloudAutomaticInvocation:               false,
			SourcePromotionToMainAuthorized:        false,
		},
	}
	sha, err := surfaceSHA(out)
	if err != nil {
		return OutputDocument{}, err
	}
	out.ConflictSurfaceSHA256 = sha
	return out, nil
}

func surfaceSHA(out OutputDocument) (string, error) {
	out.ConflictSurfaceSHA256 = ""
	return canonicalSHA(out)
}

func assetConflictClass(members []AssetMember) string {
	hasLoose := false
	hasArchive := false
	for _, member := range members {
		hasLoose = hasLoose || member.SourceKind == SourceLoose
		hasArchive = hasArchive || member.SourceKind == SourceArchive
	}
	switch {
	case hasLoose && hasArchive:
		return "loose_archive"
	case hasArchive:
		return "archive_archive"
	default:
		return "loose_loose"
	}
}

func addBlocker(blocked map[string]map[string]struct{}, modID, code string) {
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

func dedupeRisks(in []Risk) []Risk {
	if len(in) < 2 {
		return in
	}
	out := in[:1]
	for i := 1; i < len(in); i++ {
		prev := out[len(out)-1]
		if in[i] == prev {
			continue
		}
		out = append(out, in[i])
	}
	return out
}
