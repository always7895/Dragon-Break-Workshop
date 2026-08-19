package acquisitionmanifest

import (
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/proposalpipeline"
)

func TestBuildReviewedAcquisitionManifest(t *testing.T) {
	proposalBytes := mustJSON(t, proposalFixture())
	selectionBytes := mustJSON(t, SelectionSet{
		SchemaVersion: SelectionSchemaVersion,
		GameDomain:    "skyrimspecialedition",
		Records: []SelectionRecord{
			{GameScopedID: 20, FileID: 2002, FileName: "second.7z", Version: "2.0", ReviewComplete: true},
			{GameScopedID: 10, FileID: 1001, FileName: "first.7z", Version: "1.0", ReviewComplete: true},
		},
	})

	result, err := Build(proposalBytes, selectionBytes)
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if result.SchemaVersion != ResultSchemaVersion || result.Provider != ProviderNexus || result.GameDomain != "skyrimspecialedition" {
		t.Fatalf("unexpected result identity: %#v", result)
	}
	if len(result.Entries) != 2 {
		t.Fatalf("entries = %d, want 2", len(result.Entries))
	}
	if result.Entries[0].CandidateID != "nexus:skyrimspecialedition:10" || result.Entries[1].CandidateID != "nexus:skyrimspecialedition:20" {
		t.Fatalf("entries are not deterministic: %#v", result.Entries)
	}
	if result.ProposalSHA256 == "" || result.FileSelectionSHA256 == "" {
		t.Fatal("input hashes must be populated")
	}
	if !result.ProposalOnly || result.ProviderCallsMade || result.DownloadAuthorized || result.FormalProfileWrite || result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatalf("safety boundary opened: %#v", result)
	}
}

func TestBuildRejectsMissingSelection(t *testing.T) {
	proposalBytes := mustJSON(t, proposalFixture())
	selectionBytes := mustJSON(t, SelectionSet{
		SchemaVersion: SelectionSchemaVersion,
		GameDomain:    "skyrimspecialedition",
		Records: []SelectionRecord{
			{GameScopedID: 10, FileID: 1001, FileName: "first.7z", Version: "1.0", ReviewComplete: true},
		},
	})

	_, err := Build(proposalBytes, selectionBytes)
	if err == nil || !strings.Contains(err.Error(), "cover every selected") {
		t.Fatalf("Build() error = %v, want missing coverage failure", err)
	}
}

func TestBuildRejectsUnreviewedSelection(t *testing.T) {
	proposalBytes := mustJSON(t, proposalFixture())
	selectionBytes := mustJSON(t, SelectionSet{
		SchemaVersion: SelectionSchemaVersion,
		GameDomain:    "skyrimspecialedition",
		Records: []SelectionRecord{
			{GameScopedID: 10, FileID: 1001, FileName: "first.7z", Version: "1.0", ReviewComplete: false},
			{GameScopedID: 20, FileID: 2002, FileName: "second.7z", Version: "2.0", ReviewComplete: true},
		},
	})

	_, err := Build(proposalBytes, selectionBytes)
	if err == nil || !strings.Contains(err.Error(), "not review_complete") {
		t.Fatalf("Build() error = %v, want review failure", err)
	}
}

func TestBuildRejectsExtraSelection(t *testing.T) {
	proposalBytes := mustJSON(t, proposalFixture())
	selectionBytes := mustJSON(t, SelectionSet{
		SchemaVersion: SelectionSchemaVersion,
		GameDomain:    "skyrimspecialedition",
		Records: []SelectionRecord{
			{GameScopedID: 10, FileID: 1001, FileName: "first.7z", Version: "1.0", ReviewComplete: true},
			{GameScopedID: 20, FileID: 2002, FileName: "second.7z", Version: "2.0", ReviewComplete: true},
			{GameScopedID: 30, FileID: 3003, FileName: "extra.7z", Version: "3.0", ReviewComplete: true},
		},
	})

	_, err := Build(proposalBytes, selectionBytes)
	if err == nil || !strings.Contains(err.Error(), "unselected") {
		t.Fatalf("Build() error = %v, want unselected failure", err)
	}
}

func TestBuildRejectsOpenProposalSafetyBoundary(t *testing.T) {
	proposal := proposalFixture()
	proposal.DownloadAuthorized = true
	selectionBytes := mustJSON(t, SelectionSet{
		SchemaVersion: SelectionSchemaVersion,
		GameDomain:    "skyrimspecialedition",
		Records: []SelectionRecord{
			{GameScopedID: 10, FileID: 1001, FileName: "first.7z", Version: "1.0", ReviewComplete: true},
			{GameScopedID: 20, FileID: 2002, FileName: "second.7z", Version: "2.0", ReviewComplete: true},
		},
	})

	_, err := Build(mustJSON(t, proposal), selectionBytes)
	if err == nil || !strings.Contains(err.Error(), "safety boundary") {
		t.Fatalf("Build() error = %v, want safety failure", err)
	}
}

func proposalFixture() proposalpipeline.Result {
	return proposalpipeline.Result{
		SchemaVersion: proposalpipeline.SchemaVersion,
		Proposal: modlistplanner.Proposal{
			SchemaVersion: modlistplanner.ProposalSchemaVersion,
			Selected: []modlistplanner.SelectedMod{
				{ID: "nexus:skyrimspecialedition:20", Name: "Second", PluginClass: modlistplanner.PluginLight},
				{ID: "nexus:skyrimspecialedition:10", Name: "First", PluginClass: modlistplanner.PluginFull},
			},
			ProposalOnly: true,
		},
		ProposalOnly: true,
	}
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatalf("json.Marshal() error = %v", err)
	}
	return data
}
