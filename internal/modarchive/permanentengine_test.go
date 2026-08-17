package modarchive

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestPermanentModNameValidation(t *testing.T) {
	if _, err := validatePermanentModName("My Safe Mod", false); err != nil {
		t.Fatal(err)
	}
	for _, bad := range []string{"", "../evil", "CON", "_ModOpsOwned", "a/b"} {
		if _, err := validatePermanentModName(bad, false); err == nil {
			t.Fatalf("expected rejection for %q", bad)
		}
	}
	if _, err := validatePermanentModName(PermanentQualificationPrefix+"abc123", true); err != nil {
		t.Fatal(err)
	}
}

func TestPersistentWriteSetIncludesOwnershipMetadata(t *testing.T) {
	mo2 := filepath.Join(t.TempDir(), "MO2")
	mod := filepath.Join(mo2, "mods", "Test")
	p := Plan{Entries: []PlanEntry{{TargetPath: "SKSE/Plugins/a.ini"}, {TargetPath: "textures/a.dds"}}}
	got, _, err := persistentFinalWriteSet(mo2, mod, p)
	if err != nil {
		t.Fatal(err)
	}
	need := map[string]bool{"mods/Test": false, "mods/Test/.modops-owner.json": false, "mods/Test/.modops-install.json": false, "mods/Test/SKSE": false, "mods/Test/SKSE/Plugins": false, "mods/Test/SKSE/Plugins/a.ini": false, "mods/Test/textures": false, "mods/Test/textures/a.dds": false}
	for _, v := range got {
		if _, ok := need[v]; ok {
			need[v] = true
		}
	}
	for k, v := range need {
		if !v {
			t.Fatalf("missing %s in %v", k, got)
		}
	}
}

func TestTopLevelAddedExactly(t *testing.T) {
	before := TopLevelInventory{Entries: []TopLevelEntry{{Name: "A", Kind: "DIRECTORY"}}}
	after := TopLevelInventory{Entries: []TopLevelEntry{{Name: "A", Kind: "DIRECTORY"}, {Name: "B", Kind: "DIRECTORY"}}}
	if !topLevelAddedExactly(before, after, "B") {
		t.Fatal("expected exact addition")
	}
	after.Entries = append(after.Entries, TopLevelEntry{Name: "C", Kind: "DIRECTORY"})
	if topLevelAddedExactly(before, after, "B") {
		t.Fatal("unexpected extra addition accepted")
	}
}

func TestPermanentTransactionCommitCleanupAndFailureMatrix(t *testing.T) {
	old := permanentProcessInventory
	permanentProcessInventory = func() ProcessInventory {
		return ProcessInventory{Evaluated: true, BlockedNames: blockedProcessNames(), ActiveBlocked: []string{}}
	}
	defer func() { permanentProcessInventory = old }()

	root := t.TempDir()
	archive := filepath.Join(root, "fixture.zip")
	// Reuse the package fixture bytes so Prepare exercises the real archive path.
	srcFixture := filepath.Join("..", "..", "fixtures", "v440", "synthetic-harmless-mod.zip")
	data, err := os.ReadFile(srcFixture)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(archive, data, 0o600); err != nil {
		t.Fatal(err)
	}
	prep, err := Prepare(archive, filepath.Join(root, "staging"))
	if err != nil {
		t.Fatal(err)
	}

	mo2 := filepath.Join(root, "MO2")
	profile := filepath.Join(mo2, "profiles", "Formal")
	mods := filepath.Join(mo2, "mods")
	overwrite := filepath.Join(mo2, "overwrite")
	for _, d := range []string{profile, mods, overwrite} {
		if err := os.MkdirAll(d, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	for _, name := range []string{"modlist.txt", "plugins.txt", "loadorder.txt"} {
		if err := os.WriteFile(filepath.Join(profile, name), []byte("# test\r\n"), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(mo2, "ModOrganizer.exe"), []byte("exe"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(mo2, "ModOrganizer.ini"), []byte("ini"), 0o600); err != nil {
		t.Fatal(err)
	}
	exeID, err := captureTargetFile(filepath.Join(mo2, "ModOrganizer.exe"))
	if err != nil {
		t.Fatal(err)
	}
	iniID, err := captureTargetFile(filepath.Join(mo2, "ModOrganizer.ini"))
	if err != nil {
		t.Fatal(err)
	}
	profSnap, err := SnapshotTree(profile)
	if err != nil {
		t.Fatal(err)
	}
	owSnap, err := SnapshotTree(overwrite)
	if err != nil {
		t.Fatal(err)
	}
	modsSnap, err := snapshotTopLevel(mods)
	if err != nil {
		t.Fatal(err)
	}
	current := TargetPreflightReport{Passed: true, MO2Root: mo2, ProfileName: "Formal", ProfileRoot: profile, ModsRoot: mods, OverwriteRoot: overwrite, ModOrganizerExe: exeID, ModOrganizerIni: iniID, FormalProfileSnapshot: profSnap, OverwriteSnapshot: owSnap, ModsTopLevelInventory: modsSnap, Archive: prep.IdentityBefore, InstallPlan: prep.Plan}
	accepted := current
	modName := PermanentQualificationPrefix + "abc123def456"
	pre, err := RunPermanentCandidatePreflight("test", prep, current, accepted, modName, PermanentPreflightQualification)
	if err != nil {
		t.Fatal(err)
	}
	rep, err := RunPermanentInstallTransaction("test", prep, current, pre, filepath.Join(root, "journal", "success.json"), PermanentFailNone, true)
	if err != nil {
		t.Fatalf("success transaction: %v report=%+v", err, rep)
	}
	if !rep.Passed || rep.InstallResult != "PASS_COMMITTED_VERIFIED_CLEANED" || !rep.ModsInventoryRestoredAfterCleanup {
		t.Fatalf("bad success %+v", rep)
	}

	reports, err := RunPermanentInstallFailureMatrix("test", prep, current, pre, filepath.Join(root, "journals"))
	if err != nil {
		t.Fatal(err)
	}
	if !AllPermanentFailureMatrixPassed(reports) {
		t.Fatalf("failure matrix did not pass: %+v", reports)
	}
}

func writePermanentJournalFixture(t *testing.T, path string, j permanentJournal) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		t.Fatal(err)
	}
	b, err := json.MarshalIndent(j, "", "  ")
	if err != nil {
		t.Fatal(err)
	}
	b = append(b, '\n')
	if err := os.WriteFile(path, b, 0o600); err != nil {
		t.Fatal(err)
	}
}

func writeOwnedPermanentFixture(t *testing.T, root, txid string) {
	t.Helper()
	if err := os.MkdirAll(root, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, PermanentOwnerMarkerName), permanentOwnerBytes(txid, "PERMANENT_MOD"), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestPermanentRecoveryJournalBindsCanonicalModsRootAndPaths(t *testing.T) {
	root := t.TempDir()
	modsRoot := filepath.Join(root, "MO2", "mods")
	if err := os.MkdirAll(modsRoot, 0o700); err != nil {
		t.Fatal(err)
	}
	txid := "abcdef123456"
	modName := "Safe Disabled Mod"
	stage := filepath.Join(modsRoot, PermanentStagePrefix+txid)
	final := filepath.Join(modsRoot, modName)
	writeOwnedPermanentFixture(t, final, txid)
	journal := filepath.Join(root, "journals", txid+".json")
	writePermanentJournalFixture(t, journal, permanentJournal{
		SchemaVersion: "modops.v440-permanent-recovery-journal.v2",
		TransactionID: txid,
		ModName:       modName,
		ModsRoot:      modsRoot,
		StagePath:     stage,
		FinalPath:     final,
		State:         "COMMITTED",
	})
	if err := RecoverPermanentJournal(journal, modsRoot); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Lstat(final); !os.IsNotExist(err) {
		t.Fatalf("expected owned final MOD removal, stat err=%v", err)
	}
	if _, err := os.Lstat(journal); !os.IsNotExist(err) {
		t.Fatalf("expected journal removal, stat err=%v", err)
	}
}

func TestPermanentRecoveryJournalRejectsTamperedModsRoot(t *testing.T) {
	root := t.TempDir()
	acceptedMods := filepath.Join(root, "MO2", "mods")
	evilMods := filepath.Join(root, "Elsewhere", "mods")
	for _, d := range []string{acceptedMods, evilMods} {
		if err := os.MkdirAll(d, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	txid := "abcdef123456"
	modName := "Safe Disabled Mod"
	evilFinal := filepath.Join(evilMods, modName)
	writeOwnedPermanentFixture(t, evilFinal, txid)
	journal := filepath.Join(root, "journals", txid+".json")
	writePermanentJournalFixture(t, journal, permanentJournal{
		SchemaVersion: "modops.v440-permanent-recovery-journal.v2",
		TransactionID: txid,
		ModName:       modName,
		ModsRoot:      evilMods,
		StagePath:     filepath.Join(evilMods, PermanentStagePrefix+txid),
		FinalPath:     evilFinal,
		State:         "COMMITTED",
	})
	if err := RecoverPermanentJournal(journal, acceptedMods); err == nil {
		t.Fatal("expected tampered mods_root rejection")
	}
	if _, err := os.Lstat(evilFinal); err != nil {
		t.Fatalf("tampered recovery must not delete external owned tree: %v", err)
	}
}

func TestPermanentRecoveryJournalRejectsTamperedDerivedPaths(t *testing.T) {
	root := t.TempDir()
	modsRoot := filepath.Join(root, "MO2", "mods")
	if err := os.MkdirAll(modsRoot, 0o700); err != nil {
		t.Fatal(err)
	}
	txid := "abcdef123456"
	modName := "Safe Disabled Mod"
	wrongFinal := filepath.Join(modsRoot, "Other Disabled Mod")
	writeOwnedPermanentFixture(t, wrongFinal, txid)
	journal := filepath.Join(root, "journals", txid+".json")
	writePermanentJournalFixture(t, journal, permanentJournal{
		SchemaVersion: "modops.v440-permanent-recovery-journal.v2",
		TransactionID: txid,
		ModName:       modName,
		ModsRoot:      modsRoot,
		StagePath:     filepath.Join(modsRoot, PermanentStagePrefix+txid+"-tampered"),
		FinalPath:     wrongFinal,
		State:         "COMMITTED",
	})
	if err := RecoverPermanentJournal(journal, modsRoot); err == nil {
		t.Fatal("expected tampered stage/final path rejection")
	}
	if _, err := os.Lstat(wrongFinal); err != nil {
		t.Fatalf("tampered recovery must not delete mismatched final tree: %v", err)
	}
}

func TestPermanentRecoveryJournalRejectsInvalidTransactionID(t *testing.T) {
	root := t.TempDir()
	modsRoot := filepath.Join(root, "MO2", "mods")
	if err := os.MkdirAll(modsRoot, 0o700); err != nil {
		t.Fatal(err)
	}
	journal := filepath.Join(root, "journals", "bad.json")
	writePermanentJournalFixture(t, journal, permanentJournal{
		SchemaVersion: "modops.v440-permanent-recovery-journal.v2",
		TransactionID: "../../bad",
		ModName:       "Safe Disabled Mod",
		ModsRoot:      modsRoot,
		StagePath:     filepath.Join(modsRoot, "bad"),
		FinalPath:     filepath.Join(modsRoot, "Safe Disabled Mod"),
		State:         "COMMITTED",
	})
	if err := RecoverPermanentJournal(journal, modsRoot); err == nil {
		t.Fatal("expected invalid transaction ID rejection")
	}
}
