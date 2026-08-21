package externalmasterreview

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/plugindependency"
)

func TestBuildReviewedExternalMasterDisposition(t *testing.T) {
	surfaceBytes := mustSurfaceBytes(t, baseSurface())
	surfaceDocSHA := sha256Upper(surfaceBytes)
	var surface plugindependency.Surface
	if err := json.Unmarshal(surfaceBytes, &surface); err != nil {
		t.Fatal(err)
	}
	review := ReviewDocument{
		SchemaVersion:                               ReviewSchemaVersion,
		SourcePluginDependencySurfaceDocumentSHA256: surfaceDocSHA,
		SourcePluginDependencySurfaceSHA256:         surface.PluginDependencySurfaceSHA256,
		Decisions: []ReviewDecision{
			{Name: "Update.esm", Disposition: DispositionExpectedExternalMaster, ReviewCompleted: true, Rationale: "Reviewed as an external dependency for a later resolution stage."},
			{Name: "Skyrim.esm", Disposition: DispositionExpectedPlatformMaster, ReviewCompleted: true, Rationale: "Reviewed as a platform master without resolving bytes here."},
		},
	}
	reviewBytes := mustJSON(t, review)
	doc, err := Build(surfaceBytes, reviewBytes, defaultOptions())
	if err != nil {
		t.Fatalf("Build: %v", err)
	}
	if doc.DistinctExternalMasterCount != 2 || doc.ExternalMasterReferenceCount != 2 || doc.ExpectedPlatformMasterCount != 1 || doc.ExpectedExternalMasterCount != 1 || doc.BlockedExternalMasterCount != 0 {
		t.Fatalf("unexpected counts: %+v", doc)
	}
	if len(doc.ExternalMasters) != 2 || doc.ExternalMasters[0].Name != "Skyrim.esm" || doc.ExternalMasters[1].Name != "Update.esm" {
		t.Fatalf("unexpected deterministic order: %+v", doc.ExternalMasters)
	}
	if doc.ExternalMasters[0].ReferenceCount != 1 || doc.ExternalMasters[0].ReferencedBy[0] != "A.esp" {
		t.Fatalf("unexpected Skyrim.esm references: %+v", doc.ExternalMasters[0])
	}
	if doc.ExternalMasters[1].ReferenceCount != 1 || doc.ExternalMasters[1].ReferencedBy[0] != "B.esp" {
		t.Fatalf("unexpected Update.esm references: %+v", doc.ExternalMasters[1])
	}
	if !doc.ExactExternalMasterCoverageReviewed || !doc.ExternalMasterNameCasingUnambiguous || !doc.ReviewDecisionsComplete || doc.RawReviewRationaleSerialized || doc.ExternalMasterResolutionAuthorized {
		t.Fatalf("unexpected review boundary: %+v", doc)
	}
	if doc.FilesystemReadsMade || doc.FilesystemWritesMade || doc.ProviderCallsMade || doc.NetworkCallsMade || doc.Installation || doc.FormalProfileWrite || doc.ModActivation || doc.LOOTApply || doc.LoadOrderPlanning || doc.LoadOrderApply || doc.RuntimeSupervisorIntegration || doc.CloudAutomaticInvocation || doc.ProductionScopeIncluded || !doc.DevelopmentOnly {
		t.Fatalf("safety boundary opened: %+v", doc)
	}
	encoded := string(mustJSON(t, doc))
	if strings.Contains(encoded, "Reviewed as a platform master") || strings.Contains(encoded, "Reviewed as an external dependency") {
		t.Fatal("raw review rationale leaked into disposition output")
	}
}

func TestBuildRejectsMissingReviewCoverage(t *testing.T) {
	surfaceBytes := mustSurfaceBytes(t, baseSurface())
	var surface plugindependency.Surface
	if err := json.Unmarshal(surfaceBytes, &surface); err != nil {
		t.Fatal(err)
	}
	review := ReviewDocument{
		SchemaVersion:                               ReviewSchemaVersion,
		SourcePluginDependencySurfaceDocumentSHA256: sha256Upper(surfaceBytes),
		SourcePluginDependencySurfaceSHA256:         surface.PluginDependencySurfaceSHA256,
		Decisions: []ReviewDecision{
			{Name: "Skyrim.esm", Disposition: DispositionExpectedPlatformMaster, ReviewCompleted: true, Rationale: "reviewed"},
		},
	}
	_, err := Build(surfaceBytes, mustJSON(t, review), defaultOptions())
	if !errors.Is(err, ErrReviewCoverage) {
		t.Fatalf("expected ErrReviewCoverage, got %v", err)
	}
}

func TestBuildRejectsDuplicateReviewDecision(t *testing.T) {
	surfaceBytes := mustSurfaceBytes(t, baseSurface())
	var surface plugindependency.Surface
	if err := json.Unmarshal(surfaceBytes, &surface); err != nil {
		t.Fatal(err)
	}
	review := ReviewDocument{
		SchemaVersion:                               ReviewSchemaVersion,
		SourcePluginDependencySurfaceDocumentSHA256: sha256Upper(surfaceBytes),
		SourcePluginDependencySurfaceSHA256:         surface.PluginDependencySurfaceSHA256,
		Decisions: []ReviewDecision{
			{Name: "Skyrim.esm", Disposition: DispositionExpectedPlatformMaster, ReviewCompleted: true, Rationale: "reviewed"},
			{Name: "Skyrim.esm", Disposition: DispositionExpectedExternalMaster, ReviewCompleted: true, Rationale: "duplicate"},
		},
	}
	_, err := Build(surfaceBytes, mustJSON(t, review), defaultOptions())
	if !errors.Is(err, ErrReviewCoverage) {
		t.Fatalf("expected ErrReviewCoverage, got %v", err)
	}
}

func TestBuildRejectsExternalMasterCaseAmbiguity(t *testing.T) {
	surface := baseSurface()
	surface.Plugins[1].Masters[0].Name = "skyrim.esm"
	surface.Plugins[1].Masters = []plugindependency.MasterReference{
		{Name: "skyrim.esm", Internal: false},
		{Name: "A.esp", Internal: true, ResolvedTargetRelativePath: "A.esp"},
	}
	surface.Plugins[1].MasterCount = len(surface.Plugins[1].Masters)
	surface.TotalMasterReferenceCount = 3
	surface.InternalMasterReferenceCount = 1
	surface.ExternalMasterReferenceCount = 2
	surface.PluginDependencySurfaceSHA256 = dependencySurfaceSHA256(surface.RuntimeSurfaceAuditDocumentSHA256, surface.SourceRuntimeSurfaceAuditSHA256, surface.DestinationID, surface.Plugins)
	surfaceBytes := mustJSON(t, surface)
	review := ReviewDocument{
		SchemaVersion:                               ReviewSchemaVersion,
		SourcePluginDependencySurfaceDocumentSHA256: sha256Upper(surfaceBytes),
		SourcePluginDependencySurfaceSHA256:         surface.PluginDependencySurfaceSHA256,
		Decisions: []ReviewDecision{
			{Name: "Skyrim.esm", Disposition: DispositionExpectedPlatformMaster, ReviewCompleted: true, Rationale: "reviewed"},
		},
	}
	_, err := Build(surfaceBytes, mustJSON(t, review), defaultOptions())
	if !errors.Is(err, ErrExternalMasterAmbiguity) {
		t.Fatalf("expected ErrExternalMasterAmbiguity, got %v", err)
	}
}

func TestBuildRejectsSurfaceHashDrift(t *testing.T) {
	surface := baseSurface()
	surface.PluginDependencySurfaceSHA256 = strings.Repeat("F", 64)
	surfaceBytes := mustJSON(t, surface)
	review := ReviewDocument{
		SchemaVersion:                               ReviewSchemaVersion,
		SourcePluginDependencySurfaceDocumentSHA256: sha256Upper(surfaceBytes),
		SourcePluginDependencySurfaceSHA256:         surface.PluginDependencySurfaceSHA256,
		Decisions: []ReviewDecision{
			{Name: "Skyrim.esm", Disposition: DispositionExpectedPlatformMaster, ReviewCompleted: true, Rationale: "reviewed"},
			{Name: "Update.esm", Disposition: DispositionExpectedExternalMaster, ReviewCompleted: true, Rationale: "reviewed"},
		},
	}
	_, err := Build(surfaceBytes, mustJSON(t, review), defaultOptions())
	if !errors.Is(err, ErrUnsafeDependencySurface) {
		t.Fatalf("expected ErrUnsafeDependencySurface, got %v", err)
	}
}

func TestBuildRejectsReviewCaseDrift(t *testing.T) {
	surfaceBytes := mustSurfaceBytes(t, baseSurface())
	var surface plugindependency.Surface
	if err := json.Unmarshal(surfaceBytes, &surface); err != nil {
		t.Fatal(err)
	}
	review := ReviewDocument{
		SchemaVersion:                               ReviewSchemaVersion,
		SourcePluginDependencySurfaceDocumentSHA256: sha256Upper(surfaceBytes),
		SourcePluginDependencySurfaceSHA256:         surface.PluginDependencySurfaceSHA256,
		Decisions: []ReviewDecision{
			{Name: "skyrim.esm", Disposition: DispositionExpectedPlatformMaster, ReviewCompleted: true, Rationale: "reviewed"},
			{Name: "Update.esm", Disposition: DispositionExpectedExternalMaster, ReviewCompleted: true, Rationale: "reviewed"},
		},
	}
	_, err := Build(surfaceBytes, mustJSON(t, review), defaultOptions())
	if !errors.Is(err, ErrReviewCoverage) {
		t.Fatalf("expected ErrReviewCoverage, got %v", err)
	}
}

func TestBuildAllowsNoExternalMastersWithEmptyReview(t *testing.T) {
	surface := baseSurface()
	surface.Plugins[0].Masters = nil
	surface.Plugins[0].MasterCount = 0
	surface.Plugins[1].Masters = []plugindependency.MasterReference{{Name: "A.esp", Internal: true, ResolvedTargetRelativePath: "A.esp"}}
	surface.Plugins[1].MasterCount = 1
	surface.TotalMasterReferenceCount = 1
	surface.InternalMasterReferenceCount = 1
	surface.ExternalMasterReferenceCount = 0
	surface.PluginDependencySurfaceSHA256 = dependencySurfaceSHA256(surface.RuntimeSurfaceAuditDocumentSHA256, surface.SourceRuntimeSurfaceAuditSHA256, surface.DestinationID, surface.Plugins)
	surfaceBytes := mustJSON(t, surface)
	review := ReviewDocument{
		SchemaVersion:                               ReviewSchemaVersion,
		SourcePluginDependencySurfaceDocumentSHA256: sha256Upper(surfaceBytes),
		SourcePluginDependencySurfaceSHA256:         surface.PluginDependencySurfaceSHA256,
		Decisions:                                   []ReviewDecision{},
	}
	doc, err := Build(surfaceBytes, mustJSON(t, review), defaultOptions())
	if err != nil {
		t.Fatalf("Build: %v", err)
	}
	if doc.DistinctExternalMasterCount != 0 || doc.ExternalMasterReferenceCount != 0 || len(doc.ExternalMasters) != 0 {
		t.Fatalf("unexpected external masters: %+v", doc)
	}
}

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
		TES4HeadersParsed:               true,
		MasterReferencesInventoried:    true,
		PluginBasenamesUnambiguous:     true,
		InternalDependencyGraphAcyclic: true,
		ReadOnlyAudit:                   true,
		FilesystemReadsMade:             true,
		FilesystemWritesMade:            false,
		ProviderCallsMade:               false,
		NetworkCallsMade:                false,
		Installation:                    false,
		FormalProfileWrite:              false,
		ModActivation:                   false,
		LOOTApply:                       false,
		LoadOrderPlanning:               false,
		LoadOrderApply:                  false,
		RuntimeSupervisorIntegration:    false,
		CloudAutomaticInvocation:        false,
		ProductionScopeIncluded:         false,
		DevelopmentOnly:                 true,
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
