package modarchive

import (
	"path/filepath"
	"reflect"
	"testing"
)

func TestPermanentPreflightHelpers(t *testing.T) {
	plan := Plan{
		SchemaVersion: "modops.v440-archive-install-plan.v1",
		ArchiveType:   "ZIP",
		Layout:        "DATA_FOLDER",
		StripPrefix:   "Data/",
		Entries: []PlanEntry{
			{ArchivePath: "Data/Interface/A.txt", TargetPath: "Interface/A.txt", SizeBytes: 1},
			{ArchivePath: "Data/SKSE/Plugins/B.ini", TargetPath: "SKSE/Plugins/B.ini", SizeBytes: 1},
		},
		TotalBytes: 2,
		ASCIIOnly:  true,
		FailClosed: true,
	}
	root := filepath.Join(t.TempDir(), "MO2")
	candidate := filepath.Join(root, "mods", PermanentCandidatePrefix+"abc")
	got, _, err := prospectivePermanentWriteSet(root, candidate, plan)
	if err != nil {
		t.Fatal(err)
	}
	wantSuffixes := []string{
		"mods/" + PermanentCandidatePrefix + "abc",
		"mods/" + PermanentCandidatePrefix + "abc/Interface",
		"mods/" + PermanentCandidatePrefix + "abc/Interface/A.txt",
		"mods/" + PermanentCandidatePrefix + "abc/SKSE",
		"mods/" + PermanentCandidatePrefix + "abc/SKSE/Plugins",
		"mods/" + PermanentCandidatePrefix + "abc/SKSE/Plugins/B.ini",
	}
	if !reflect.DeepEqual(got, wantSuffixes) {
		t.Fatalf("write-set mismatch\n got=%v\nwant=%v", got, wantSuffixes)
	}
	if modlistMentionsCandidate([]byte("+Other\r\n-"+PermanentCandidatePrefix+"abc\r\n"), PermanentCandidatePrefix+"abc") != true {
		t.Fatal("candidate modlist detection failed")
	}
	if len(pluginCandidates(plan)) != 0 {
		t.Fatal("unexpected plugin candidates")
	}
	plan.Entries = append(plan.Entries, PlanEntry{ArchivePath: "Data/Test.esp", TargetPath: "Test.esp", SizeBytes: 1})
	if got := pluginCandidates(plan); len(got) != 1 || got[0] != "Test.esp" {
		t.Fatalf("plugin candidate detection mismatch: %v", got)
	}
}
