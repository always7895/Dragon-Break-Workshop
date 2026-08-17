package modarchive

import (
	"os"
	"path/filepath"
	"testing"
)

func TestRealCanaryProfileFilesExcludeSaves(t *testing.T) {
	root := t.TempDir()
	for _, p := range []string{"modlist.txt", "plugins.txt", "loadorder.txt", "skyrim.ini", "saves/a.ess", "_saves/b.ess"} {
		abs := filepath.Join(root, filepath.FromSlash(p))
		if err := os.MkdirAll(filepath.Dir(abs), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(abs, []byte(p), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	files, err := realCanaryProfileFiles(root)
	if err != nil {
		t.Fatal(err)
	}
	for _, rel := range files {
		if rel == "saves/a.ess" || rel == "_saves/b.ess" {
			t.Fatalf("save leaked into canary profile copy: %s", rel)
		}
	}
}

func TestCrossPackageContentIdentityIgnoresPathAndMtime(t *testing.T) {
	a := Identity{Path: `C:\\old\\synthetic-harmless-mod.zip`, Filename: "synthetic-harmless-mod.zip", SizeBytes: 852, SHA256: "ABCDEF", ModTimeUnixNano: 111, Stable: true}
	b := Identity{Path: `C:\\new\\synthetic-harmless-mod.zip`, Filename: "synthetic-harmless-mod.zip", SizeBytes: 852, SHA256: "abcdef", ModTimeUnixNano: 222, Stable: true}
	if sameIdentity(a, b) {
		t.Fatal("single-file runtime identity must still detect path/mtime drift")
	}
	if !SameContentIdentity(a, b) {
		t.Fatal("cross-package content lock must accept exact bytes despite path/mtime drift")
	}
}

func TestCrossPackageContentIdentityRejectsContentDrift(t *testing.T) {
	base := Identity{Path: "a", Filename: "synthetic-harmless-mod.zip", SizeBytes: 852, SHA256: "ABCDEF", ModTimeUnixNano: 111, Stable: true}
	cases := []Identity{
		{Path: "b", Filename: "synthetic-harmless-mod.zip", SizeBytes: 853, SHA256: "ABCDEF", ModTimeUnixNano: 222, Stable: true},
		{Path: "b", Filename: "synthetic-harmless-mod.zip", SizeBytes: 852, SHA256: "000000", ModTimeUnixNano: 222, Stable: true},
		{Path: "b", Filename: "other.zip", SizeBytes: 852, SHA256: "ABCDEF", ModTimeUnixNano: 222, Stable: true},
		{Path: "b", Filename: "synthetic-harmless-mod.zip", SizeBytes: 852, SHA256: "ABCDEF", ModTimeUnixNano: 222, Stable: false},
	}
	for i, got := range cases {
		if SameContentIdentity(base, got) {
			t.Fatalf("content drift case %d was accepted", i)
		}
	}
}

func TestAcceptedInstallPlanMustRemainExact(t *testing.T) {
	p := Plan{SchemaVersion: "modops.v440-archive-install-plan.v1", ArchiveType: "ZIP", Layout: "DATA_FOLDER", StripPrefix: "Data/", Entries: []PlanEntry{{ArchivePath: "Data/a.txt", TargetPath: "a.txt", SizeBytes: 1}}, TotalBytes: 1, ASCIIOnly: true, FailClosed: true}
	if !SameInstallPlan(p, p) {
		t.Fatal("identical install plan rejected")
	}
	q := p
	q.Entries = append([]PlanEntry(nil), p.Entries...)
	q.Entries[0].TargetPath = "b.txt"
	if SameInstallPlan(p, q) {
		t.Fatal("changed install plan accepted")
	}
}
