package externalmasterreview

import (
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/plugindependency"
)

func baseSurface() plugindependency.Surface {
	surface := plugindependency.Surface{
		SchemaVersion:                     plugindependency.SchemaVersion,
		Provider:                          "nexusmods",
		GameDomain:                        "skyrimspecialedition",
		RuntimeSurfaceAuditDocumentSHA256: strings.Repeat("A", 64),
		SourceRuntimeSurfaceAuditSHA256:   strings.Repeat("B", 64),
		DestinationID:                     "modops-dev-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
		Plugins: []plugindependency.PluginDependency{
			{
				TargetRelativePath: "A.esp",
				PluginName:         "A.esp",
				SizeBytes:          12,
				SHA256:             strings.Repeat("C", 64),
				Masters: []plugindependency.MasterReference{
					{Name: "Skyrim.esm", Internal: false},
				},
				MasterCount: 1,
			},
			{
				TargetRelativePath: "B.esp",
				PluginName:         "B.esp",
				SizeBytes:          16,
				SHA256:             strings.Repeat("D", 64),
				Masters: []plugindependency.MasterReference{
					{Name: "Update.esm", Internal: false},
					{Name: "A.esp", Internal: true, ResolvedTargetRelativePath: "A.esp"},
				},
				MasterCount: 2,
			},
		},
		VerifiedPluginCount:            2,
		VerifiedPluginBytes:            28,
		TotalMasterReferenceCount:      3,
		InternalMasterReferenceCount:   1,
		ExternalMasterReferenceCount:   2,
		ExactPluginCoverageRechecked:   true,
		PluginFileIdentityRechecked:    true,
		TES4HeadersParsed:              true,
		MasterReferencesInventoried:    true,
		PluginBasenamesUnambiguous:     true,
		InternalDependencyGraphAcyclic: true,
		ReadOnlyAudit:                  true,
		FilesystemReadsMade:            true,
		FilesystemWritesMade:           false,
		ProviderCallsMade:              false,
		NetworkCallsMade:               false,
		Installation:                   false,
		FormalProfileWrite:             false,
		ModActivation:                  false,
		LOOTApply:                      false,
		LoadOrderPlanning:              false,
		LoadOrderApply:                 false,
		RuntimeSupervisorIntegration:   false,
		CloudAutomaticInvocation:       false,
		ProductionScopeIncluded:        false,
		DevelopmentOnly:                true,
	}
	surface.PluginDependencySurfaceSHA256 = dependencySurfaceSHA256(surface.RuntimeSurfaceAuditDocumentSHA256, surface.SourceRuntimeSurfaceAuditSHA256, surface.DestinationID, surface.Plugins)
	return surface
}

func mustSurfaceBytes(t *testing.T, surface plugindependency.Surface) []byte {
	t.Helper()
	surface.PluginDependencySurfaceSHA256 = dependencySurfaceSHA256(surface.RuntimeSurfaceAuditDocumentSHA256, surface.SourceRuntimeSurfaceAuditSHA256, surface.DestinationID, surface.Plugins)
	return mustJSON(t, surface)
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func defaultOptions() Options {
	return Options{
		MaxPluginCount:             256,
		MaxMasterReferences:        4096,
		MaxDistinctExternalMasters: 256,
		MaxReviewRationaleBytes:    2048,
	}
}
