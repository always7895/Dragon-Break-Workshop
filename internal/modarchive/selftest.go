package modarchive

import (
	"fmt"
	"os"
	"path/filepath"
)

// VerifyContracts exercises the complete synthetic archive -> canary -> rollback
// path and all fixed failure-injection points without touching the real MO2 tree.
func VerifyContracts(packageRoot string) error {
	archive := filepath.Join(packageRoot, "fixtures", "v440", "synthetic-harmless-mod.zip")
	root, err := os.MkdirTemp("", "modops-v440-archive-selftest-*")
	if err != nil {
		return err
	}
	defer os.RemoveAll(root)
	prep, err := Prepare(archive, filepath.Join(root, "staging"))
	if err != nil {
		return fmt.Errorf("prepare synthetic archive: %w", err)
	}
	s, err := CreateSyntheticFormalEnvironment(filepath.Join(root, "success"))
	if err != nil {
		return err
	}
	success, err := RunTransaction(prep, s, FailNone)
	if err != nil || success.TransactionResult != "PASS_ROLLED_BACK" {
		return fmt.Errorf("synthetic canary transaction: %v result=%s", err, success.TransactionResult)
	}
	reports, err := RunFailureMatrix(prep, filepath.Join(root, "failures"))
	if err != nil {
		return err
	}
	if !AllFailureMatrixPassed(reports) {
		return fmt.Errorf("failure injection matrix did not pass")
	}
	points := RealFailurePoints()
	if len(points) != 8 {
		return fmt.Errorf("real MO2 failure matrix must expose exactly 8 scenarios, got %d", len(points))
	}
	seen := map[FailurePoint]bool{}
	for _, point := range points {
		if point == FailNone || seen[point] {
			return fmt.Errorf("invalid or duplicate real MO2 failure point: %s", point)
		}
		seen[point] = true
	}
	if err := verifyPermanentInstallContracts(packageRoot, filepath.Join(root, "permanent")); err != nil {
		return fmt.Errorf("permanent install engine: %w", err)
	}
	return nil
}

func verifyPermanentInstallContracts(packageRoot, root string) error {
	if err := os.MkdirAll(root, 0o700); err != nil {
		return err
	}
	old := permanentProcessInventory
	permanentProcessInventory = func() ProcessInventory {
		return ProcessInventory{Evaluated: true, BlockedNames: blockedProcessNames(), ActiveBlocked: []string{}}
	}
	defer func() { permanentProcessInventory = old }()

	archive := filepath.Join(packageRoot, "fixtures", "v440", "synthetic-harmless-mod.zip")
	prep, err := Prepare(archive, filepath.Join(root, "staging"))
	if err != nil {
		return err
	}
	mo2 := filepath.Join(root, "MO2")
	profile := filepath.Join(mo2, "profiles", "Formal")
	mods := filepath.Join(mo2, "mods")
	overwrite := filepath.Join(mo2, "overwrite")
	for _, d := range []string{profile, mods, overwrite} {
		if err := os.MkdirAll(d, 0o700); err != nil {
			return err
		}
	}
	for _, name := range []string{"modlist.txt", "plugins.txt", "loadorder.txt"} {
		if err := os.WriteFile(filepath.Join(profile, name), []byte("# permanent self-test\r\n"), 0o600); err != nil {
			return err
		}
	}
	if err := os.WriteFile(filepath.Join(mo2, "ModOrganizer.exe"), []byte("exe"), 0o600); err != nil {
		return err
	}
	if err := os.WriteFile(filepath.Join(mo2, "ModOrganizer.ini"), []byte("ini"), 0o600); err != nil {
		return err
	}
	exeID, err := captureTargetFile(filepath.Join(mo2, "ModOrganizer.exe"))
	if err != nil {
		return err
	}
	iniID, err := captureTargetFile(filepath.Join(mo2, "ModOrganizer.ini"))
	if err != nil {
		return err
	}
	profSnap, err := SnapshotTree(profile)
	if err != nil {
		return err
	}
	owSnap, err := SnapshotTree(overwrite)
	if err != nil {
		return err
	}
	modsSnap, err := snapshotTopLevel(mods)
	if err != nil {
		return err
	}
	current := TargetPreflightReport{Passed: true, GameRoot: filepath.Join(root, "Game"), MO2Root: mo2, ProfileName: "Formal", ProfileRoot: profile, ModsRoot: mods, OverwriteRoot: overwrite, ModOrganizerExe: exeID, ModOrganizerIni: iniID, FormalProfileSnapshot: profSnap, OverwriteSnapshot: owSnap, ModsTopLevelInventory: modsSnap, Archive: prep.IdentityBefore, InstallPlan: prep.Plan}
	accepted := current

	qName := PermanentQualificationPrefix + "selftest0001"
	qpre, err := RunPermanentCandidatePreflight("self-test", prep, current, accepted, qName, PermanentPreflightQualification)
	if err != nil {
		return err
	}
	qSuccess, err := RunPermanentInstallTransaction("self-test", prep, current, qpre, filepath.Join(root, "journals", "qual-success.json"), PermanentFailNone, true)
	if err != nil {
		return err
	}
	if !qSuccess.Passed || qSuccess.InstallResult != "PASS_COMMITTED_VERIFIED_CLEANED" {
		return fmt.Errorf("qualification success result %s", qSuccess.InstallResult)
	}
	failures, err := RunPermanentInstallFailureMatrix("self-test", prep, current, qpre, filepath.Join(root, "journals", "failure"))
	if err != nil {
		return err
	}
	if !AllPermanentFailureMatrixPassed(failures) {
		return fmt.Errorf("permanent failure matrix did not pass")
	}

	prodName := "ModOps SelfTest Disabled Mod"
	prodPre, err := RunPermanentCandidatePreflight("self-test", prep, current, accepted, prodName, PermanentPreflightProduction)
	if err != nil {
		return err
	}
	prod, err := RunPermanentInstallTransaction("self-test", prep, current, prodPre, filepath.Join(root, "journals", "prod.json"), PermanentFailNone, false)
	if err != nil {
		return err
	}
	if !prod.Passed || prod.InstallResult != "PASS_COMMITTED_DISABLED" || !pathExistsOwned(prod.FinalPath, prod.TransactionID, "PERMANENT_MOD") {
		return fmt.Errorf("production install contract failed")
	}
	un, err := RunPermanentUninstall("self-test", current, prodName)
	if err != nil {
		return err
	}
	if !un.Passed || !un.ModRemoved || !un.ModsInventoryExpectedAfterRemoval {
		return fmt.Errorf("production uninstall contract failed")
	}
	return nil
}
