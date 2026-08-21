package externalmasterreview

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/plugindependency"
)

func TestBuildRejectsMissingReviewCoverage(t *testing.T) {
	surfaceBytes := mustSurfaceBytes(t, baseSurface())
	var surface plugindependency.Surface
	if err := json.Unmarshal(surfaceBytes, &surface); err != nil {
		t.Fatal(err)
	}
	review := ReviewDocument{
		SchemaVersion: ReviewSchemaVersion,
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
		SchemaVersion: ReviewSchemaVersion,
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
		SchemaVersion: ReviewSchemaVersion,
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
		SchemaVersion: ReviewSchemaVersion,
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
		SchemaVersion: ReviewSchemaVersion,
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
