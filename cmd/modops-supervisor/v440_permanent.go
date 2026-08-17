package main

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/discovery"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/modarchive"
	"skyrimmodops/supervisor/internal/outputx"
	"skyrimmodops/supervisor/internal/rc5acceptance"
)

func currentTargetForArchive(root string, prep modarchive.Prepared) (modarchive.TargetPreflightReport, error) {
	inv := discovery.Discover(discovery.Options{PackageRoot: root, ProbeLoopback: false, ProbeCLIHelp: false, HashModelFiles: false, MaxModelFiles: 4, MaxFilesPerModelRoot: 32, MaxScanDepth: 2})
	if !inv.Game.IdentityComplete {
		return modarchive.TargetPreflightReport{}, fmt.Errorf("real MO2 identity incomplete: %v", inv.Game.Problems)
	}
	return modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{
		Version:       buildinfo.Version,
		GameRoot:      inv.Game.GameRoot,
		MO2Root:       inv.Game.MO2Root,
		ProfileName:   inv.Game.SelectedProfile,
		ProfileRoot:   inv.Game.ProfileRoot,
		ModsRoot:      inv.Game.Paths["mods"],
		OverwriteRoot: inv.Game.Paths["overwrite"],
		Archive:       prep,
	})
}

func permanentJournalBase() (string, error) {
	if p := strings.TrimSpace(os.Getenv("LOCALAPPDATA")); p != "" {
		return filepath.Join(p, "SkyrimModOpsTW", "transactions"), nil
	}
	cfg, err := os.UserConfigDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(cfg, "SkyrimModOpsTW", "transactions"), nil
}

type permanentQualificationLock struct {
	SchemaVersion               string    `json:"schema_version"`
	Version                     string    `json:"version"`
	GeneratedAt                 time.Time `json:"generated_at"`
	PackageExecutableSHA256     string    `json:"package_executable_sha256"`
	PackageManifestSHA256       string    `json:"package_manifest_sha256"`
	QualificationArtifactSHA256 string    `json:"qualification_artifact_sha256"`
	QualificationArtifactSize   int64     `json:"qualification_artifact_size_bytes"`
	MO2Root                     string    `json:"mo2_root"`
	ProfileName                 string    `json:"profile_name"`
	ProfileRoot                 string    `json:"profile_root"`
	ModsRoot                    string    `json:"mods_root"`
	OverwriteRoot               string    `json:"overwrite_root"`
}

func permanentQualificationLockPath() (string, error) {
	base, err := permanentJournalBase()
	if err != nil {
		return "", err
	}
	return filepath.Join(filepath.Dir(base), "qualifications", "v440rc7-permanent-install.json"), nil
}

func writePermanentQualificationLock(root string, published outputx.Published, q modarchive.PermanentQualificationReport) error {
	if !q.Passed || !q.ProductionCommandQualified || published.ZIP == "" || !published.Audit.Passed || published.Audit.SHA256 == "" {
		return errors.New("refusing to write qualification lock for incomplete qualification")
	}
	exeSHA, manifestSHA, err := packageIdentity(root)
	if err != nil {
		return err
	}
	info, err := os.Stat(published.ZIP)
	if err != nil {
		return err
	}
	path, err := permanentQualificationLockPath()
	if err != nil {
		return err
	}
	lock := permanentQualificationLock{
		SchemaVersion:               "modops.v440-permanent-qualification-lock.v1",
		Version:                     buildinfo.Version,
		GeneratedAt:                 time.Now().UTC(),
		PackageExecutableSHA256:     strings.ToUpper(exeSHA),
		PackageManifestSHA256:       strings.ToUpper(manifestSHA),
		QualificationArtifactSHA256: strings.ToUpper(published.Audit.SHA256),
		QualificationArtifactSize:   info.Size(),
		MO2Root:                     q.Preflight.MO2Root,
		ProfileName:                 q.Preflight.ProfileName,
		ProfileRoot:                 q.Preflight.ProfileRoot,
		ModsRoot:                    q.Preflight.ModsRoot,
		OverwriteRoot:               q.Preflight.OverwriteRoot,
	}
	return atomicx.WriteJSON(path, lock)
}

func verifyPermanentQualificationLock(root, artifact string, q modarchive.PermanentQualificationReport) error {
	path, err := permanentQualificationLockPath()
	if err != nil {
		return err
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return fmt.Errorf("local permanent qualification lock: %w", err)
	}
	var lock permanentQualificationLock
	if err := json.Unmarshal(raw, &lock); err != nil {
		return fmt.Errorf("local permanent qualification lock parse: %w", err)
	}
	if lock.SchemaVersion != "modops.v440-permanent-qualification-lock.v1" || lock.Version != buildinfo.Version {
		return errors.New("local permanent qualification lock identity mismatch")
	}
	exeSHA, manifestSHA, err := packageIdentity(root)
	if err != nil {
		return err
	}
	if !strings.EqualFold(lock.PackageExecutableSHA256, exeSHA) || !strings.EqualFold(lock.PackageManifestSHA256, manifestSHA) {
		return errors.New("local permanent qualification lock package mismatch")
	}
	artifactAbs, info, err := requireQualificationArtifact(artifact)
	if err != nil {
		return err
	}
	artifactSHA, err := hashx.File(artifactAbs)
	if err != nil {
		return err
	}
	if info.Size() != lock.QualificationArtifactSize || !strings.EqualFold(artifactSHA, lock.QualificationArtifactSHA256) {
		return errors.New("qualification artifact does not match locally attested Windows qualification bytes")
	}
	if !samePathForQualification(lock.MO2Root, q.Preflight.MO2Root) || !samePathForQualification(lock.ProfileRoot, q.Preflight.ProfileRoot) || !samePathForQualification(lock.ModsRoot, q.Preflight.ModsRoot) || !samePathForQualification(lock.OverwriteRoot, q.Preflight.OverwriteRoot) || lock.ProfileName != q.Preflight.ProfileName {
		return errors.New("local permanent qualification lock target identity mismatch")
	}
	return nil
}

func requireQualificationArtifact(path string) (string, os.FileInfo, error) {
	abs, err := filepath.Abs(path)
	if err != nil {
		return "", nil, err
	}
	info, err := os.Lstat(abs)
	if err != nil {
		return "", nil, err
	}
	if !info.Mode().IsRegular() || info.Mode()&os.ModeSymlink != 0 {
		return "", nil, errors.New("qualification artifact must be a regular non-symlink file")
	}
	return abs, info, nil
}

func samePathForQualification(a, b string) bool {
	aa, errA := filepath.Abs(a)
	bb, errB := filepath.Abs(b)
	if errA != nil || errB != nil {
		return false
	}
	return strings.EqualFold(filepath.Clean(aa), filepath.Clean(bb))
}

func packageIdentity(root string) (string, string, error) {
	exe := filepath.Join(root, "ModOpsSupervisor.exe")
	exeh, err := hashx.File(exe)
	if err != nil {
		return "", "", err
	}
	manh, err := hashx.File(filepath.Join(root, "PACKAGE-MANIFEST.json"))
	if err != nil {
		return "", "", err
	}
	return strings.ToUpper(exeh), strings.ToUpper(manh), nil
}

func cmdV440PermanentInstallPreview(args []string) error {
	fs := flag.NewFlagSet("v440-permanent-install-preview", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	archive := fs.String("archive", "", "local ZIP or 7z archive")
	modName := fs.String("mod-name", "", "new disabled MO2 MOD name")
	expectedSHA := fs.String("expected-sha256", "", "required exact archive SHA-256")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if strings.TrimSpace(*archive) == "" || strings.TrimSpace(*modName) == "" || len(strings.TrimSpace(*expectedSHA)) != 64 {
		return errors.New("--archive, --mod-name and exact --expected-sha256 are required")
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	if _, err := rc5acceptance.Verify(root); err != nil {
		return fmt.Errorf("RC5 accepted checkpoint: %w", err)
	}
	prep, _, cleanup, err := prepareV440Archive(root, *archive)
	if err != nil {
		return err
	}
	defer cleanup()
	if !strings.EqualFold(prep.IdentityBefore.SHA256, *expectedSHA) {
		return errors.New("archive SHA-256 does not match --expected-sha256")
	}
	current, err := currentTargetForArchive(root, prep)
	if err != nil {
		return err
	}
	accepted, err := rc5acceptance.ReadAcceptedTargetReport(root)
	if err != nil {
		return err
	}
	report, runErr := modarchive.RunPermanentCandidatePreflight(buildinfo.Version, prep, current, accepted, *modName, modarchive.PermanentPreflightProduction)
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC7-Permanent-Install-Preview-"+time.Now().Format("20060102-150405.000"))
	}
	tx, err := outputx.Begin(*out, "V440_RC7_PERMANENT_INSTALL_PREVIEW")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "permanent-install-preview.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "current-target.json"), current); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), prep.Plan); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Printf("PERMANENT_INSTALL_PREVIEW=%s\n", passFail(report.Passed))
	fmt.Printf("MOD_NAME=%s\n", report.ModName)
	fmt.Printf("ARCHIVE_SHA256=%s\n", report.Archive.SHA256)
	fmt.Printf("PERSISTENT_WRITE_SET_COUNT=%d\n", report.PersistentWriteSetCount)
	fmt.Printf("ASSET_CONFLICT_PATHS=%d\n", report.AssetConflictPathCount)
	fmt.Printf("PLUGIN_CANDIDATES=%d\n", report.PluginCandidateCount)
	fmt.Println("FORMAL_PROFILE_WRITE_AUTHORIZED=false")
	fmt.Println("MOD_ACTIVATION_ATTEMPTED=false")
	fmt.Println("REAL_MO2_WRITE_ATTEMPTED=false")
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	if runErr != nil || !report.Passed {
		return fmt.Errorf("MODOPS_V440_RC7_PERMANENT_INSTALL_PREVIEW=FAIL: %v", runErr)
	}
	fmt.Println("MODOPS_V440_RC7_PERMANENT_INSTALL_PREVIEW=PASS")
	return nil
}

func cmdV440PermanentInstallQualification(args []string) error {
	fs := flag.NewFlagSet("v440-permanent-install-qualification", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	parent, err := rc5acceptance.Verify(root)
	if err != nil {
		return err
	}
	if !parent.Passed {
		return errors.New("RC5 accepted checkpoint did not pass")
	}
	accepted, err := rc5acceptance.ReadAcceptedTargetReport(root)
	if err != nil {
		return err
	}
	prep, _, cleanup, err := prepareV440Archive(root, v440DefaultArchive(root))
	if err != nil {
		return err
	}
	defer cleanup()
	current, err := currentTargetForArchive(root, prep)
	if err != nil {
		return err
	}
	qid := strings.ToLower(hashx.String(strings.ToUpper(prep.IdentityBefore.SHA256) + "|" + strings.ToLower(current.MO2Root) + "|v440rc7-qualification")[:12])
	modName := modarchive.PermanentQualificationPrefix + qid
	pre, err := modarchive.RunPermanentCandidatePreflight(buildinfo.Version, prep, current, accepted, modName, modarchive.PermanentPreflightQualification)
	if err != nil {
		return err
	}
	jbase, err := permanentJournalBase()
	if err != nil {
		return err
	}
	txid := modarchive.PermanentTransactionID(prep, current.MO2Root, modName)
	successJournal := modarchive.PermanentRecoveryJournalPath(jbase, txid+"-success")
	commit, err := modarchive.RunPermanentInstallTransaction(buildinfo.Version, prep, current, pre, successJournal, modarchive.PermanentFailNone, true)
	if err != nil {
		return err
	}
	failureDir := filepath.Join(jbase, "qualification-"+qid)
	failures, err := modarchive.RunPermanentInstallFailureMatrix(buildinfo.Version, prep, current, pre, failureDir)
	if err != nil {
		return err
	}
	_ = os.Remove(failureDir)
	exeSHA, manifestSHA, err := packageIdentity(root)
	if err != nil {
		return err
	}
	q := modarchive.BuildPermanentQualificationReport(buildinfo.Version, exeSHA, manifestSHA, pre, commit, failures)
	if !q.Passed {
		return errors.New("permanent install qualification matrix did not pass")
	}
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC7-Permanent-Install-Qualification-"+time.Now().Format("20060102-150405.000"))
	}
	tx, err := outputx.Begin(*out, "V440_RC7_PERMANENT_INSTALL_QUALIFICATION")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "permanent-install-qualification.json"), q); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "permanent-install-preflight.json"), pre); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "commit-cleanup.json"), commit); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "failure-matrix.json"), failures); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "current-target.json"), current); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), prep.Plan); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "permanent-install-qualification.md"), []byte(modarchive.PermanentQualificationMarkdown(q)), 0o600); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	if err := writePermanentQualificationLock(root, published, q); err != nil {
		return fmt.Errorf("write local permanent qualification lock: %w", err)
	}
	fmt.Println("V440_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("LOCAL_QUALIFICATION_LOCK_WRITTEN=true")
	fmt.Println("PERMANENT_INSTALL_QUALIFICATION=PASS")
	fmt.Println("QUALIFICATION_COMMIT_RESULT=PASS_COMMITTED_VERIFIED_CLEANED")
	fmt.Printf("FAILURE_INJECTION=%d/%d PASS\n", q.FailureScenariosPassed, q.FailureScenarioCount)
	fmt.Printf("RECOVERY_USED_SCENARIOS=%d\n", q.RecoveryUsedScenarios)
	fmt.Println("FORMAL_PROFILE_WRITE_ATTEMPTED=false")
	fmt.Println("MOD_ACTIVATION_ATTEMPTED=false")
	fmt.Println("PRODUCTION_COMMAND_QUALIFIED=true")
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	fmt.Println("MODOPS_V440_RC7_PERMANENT_INSTALL_QUALIFICATION=PASS")
	return nil
}

func readQualificationArtifact(path string) (modarchive.PermanentQualificationReport, error) {
	audit, err := outputx.AuditZIP(path, 64*1024*1024)
	if err != nil {
		return modarchive.PermanentQualificationReport{}, err
	}
	if !audit.Passed {
		return modarchive.PermanentQualificationReport{}, fmt.Errorf("qualification artifact audit failed: %v", audit.Problems)
	}
	zr, err := zip.OpenReader(path)
	if err != nil {
		return modarchive.PermanentQualificationReport{}, err
	}
	defer zr.Close()
	for _, f := range zr.File {
		if strings.EqualFold(strings.ReplaceAll(f.Name, "\\", "/"), "permanent-install-qualification.json") {
			rc, err := f.Open()
			if err != nil {
				return modarchive.PermanentQualificationReport{}, err
			}
			data, err := io.ReadAll(io.LimitReader(rc, 16*1024*1024))
			rc.Close()
			if err != nil {
				return modarchive.PermanentQualificationReport{}, err
			}
			var q modarchive.PermanentQualificationReport
			if err := json.Unmarshal(data, &q); err != nil {
				return q, err
			}
			return q, nil
		}
	}
	return modarchive.PermanentQualificationReport{}, errors.New("permanent-install-qualification.json missing")
}

func qualificationMatchesPackage(q modarchive.PermanentQualificationReport, root string) error {
	if !q.Passed || !q.ProductionCommandQualified || q.Version != buildinfo.Version || q.FailureScenarioCount != 8 || q.FailureScenariosPassed != 8 || q.RecoveryUsedScenarios != 2 || q.CommitCleanup.InstallResult != "PASS_COMMITTED_VERIFIED_CLEANED" {
		return errors.New("qualification artifact semantic contract mismatch")
	}
	exe, man, err := packageIdentity(root)
	if err != nil {
		return err
	}
	if !strings.EqualFold(exe, q.PackageExecutableSHA256) || !strings.EqualFold(man, q.PackageManifestSHA256) {
		return errors.New("qualification artifact was not produced by this exact package")
	}
	return nil
}

func qualificationCoreMatches(q modarchive.PermanentQualificationReport, pre modarchive.PermanentCandidatePreflightReport) bool {
	return samePathForQualification(q.Preflight.MO2Root, pre.MO2Root) &&
		samePathForQualification(q.Preflight.ProfileRoot, pre.ProfileRoot) &&
		samePathForQualification(q.Preflight.ModsRoot, pre.ModsRoot) &&
		samePathForQualification(q.Preflight.OverwriteRoot, pre.OverwriteRoot) &&
		q.Preflight.ProfileName == pre.ProfileName &&
		q.Preflight.ModOrganizerExe.SizeBytes == pre.ModOrganizerExe.SizeBytes &&
		strings.EqualFold(q.Preflight.ModOrganizerExe.SHA256, pre.ModOrganizerExe.SHA256) &&
		q.Preflight.ModOrganizerIni.SizeBytes == pre.ModOrganizerIni.SizeBytes &&
		strings.EqualFold(q.Preflight.ModOrganizerIni.SHA256, pre.ModOrganizerIni.SHA256) &&
		q.Preflight.BeforeFormalProfileSHA256 == pre.BeforeFormalProfileSHA256 &&
		q.Preflight.BeforeOverwriteSHA256 == pre.BeforeOverwriteSHA256 &&
		q.Preflight.BeforeModsTopLevelSHA256 == pre.BeforeModsTopLevelSHA256 &&
		strings.EqualFold(q.Preflight.FormalModlistSHA256, pre.FormalModlistSHA256)
}

func cmdV440PermanentInstall(args []string) error {
	fs := flag.NewFlagSet("v440-permanent-install", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	archive := fs.String("archive", "", "local ZIP or 7z archive")
	modName := fs.String("mod-name", "", "new disabled MO2 MOD name")
	expectedSHA := fs.String("expected-sha256", "", "exact archive SHA-256")
	qualification := fs.String("qualification-artifact", "", "RC7 Windows permanent-install qualification ZIP")
	confirm := fs.String("confirm", "", "exact confirmation string")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *confirm != modarchive.PermanentInstallConfirm {
		return errors.New("exact --confirm INSTALL-V440-DISABLED-MOD is required")
	}
	if strings.TrimSpace(*archive) == "" || strings.TrimSpace(*modName) == "" || len(strings.TrimSpace(*expectedSHA)) != 64 || strings.TrimSpace(*qualification) == "" {
		return errors.New("--archive, --mod-name, --expected-sha256 and --qualification-artifact are required")
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	if _, err := rc5acceptance.Verify(root); err != nil {
		return err
	}
	q, err := readQualificationArtifact(*qualification)
	if err != nil {
		return err
	}
	if err := qualificationMatchesPackage(q, root); err != nil {
		return err
	}
	if err := verifyPermanentQualificationLock(root, *qualification, q); err != nil {
		return err
	}
	prep, _, cleanup, err := prepareV440Archive(root, *archive)
	if err != nil {
		return err
	}
	defer cleanup()
	if !strings.EqualFold(prep.IdentityBefore.SHA256, *expectedSHA) {
		return errors.New("archive SHA-256 does not match --expected-sha256")
	}
	current, err := currentTargetForArchive(root, prep)
	if err != nil {
		return err
	}
	accepted, err := rc5acceptance.ReadAcceptedTargetReport(root)
	if err != nil {
		return err
	}
	pre, err := modarchive.RunPermanentCandidatePreflight(buildinfo.Version, prep, current, accepted, *modName, modarchive.PermanentPreflightProduction)
	if err != nil {
		return err
	}
	if !qualificationCoreMatches(q, pre) {
		return errors.New("qualification target core does not match current target")
	}
	jbase, err := permanentJournalBase()
	if err != nil {
		return err
	}
	txid := modarchive.PermanentTransactionID(prep, current.MO2Root, pre.ModName)
	journal := modarchive.PermanentRecoveryJournalPath(jbase, txid)
	report, err := modarchive.RunPermanentInstallTransaction(buildinfo.Version, prep, current, pre, journal, modarchive.PermanentFailNone, false)
	if err != nil {
		return err
	}
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC7-Permanent-Install-"+time.Now().Format("20060102-150405.000"))
	}
	tx, beginErr := outputx.Begin(*out, "V440_RC7_PERMANENT_INSTALL")
	if beginErr != nil {
		_ = modarchive.RollbackCommittedPermanentMod(report)
		return beginErr
	}
	defer tx.Abort()
	if e := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "permanent-install.json"), report); e != nil {
		_ = modarchive.RollbackCommittedPermanentMod(report)
		return e
	}
	if e := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "permanent-install-preflight.json"), pre); e != nil {
		_ = modarchive.RollbackCommittedPermanentMod(report)
		return e
	}
	if e := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), prep.Plan); e != nil {
		_ = modarchive.RollbackCommittedPermanentMod(report)
		return e
	}
	if e := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "qualification-summary.json"), q); e != nil {
		_ = modarchive.RollbackCommittedPermanentMod(report)
		return e
	}
	published, e := tx.Commit()
	if e != nil {
		_ = modarchive.RollbackCommittedPermanentMod(report)
		return e
	}
	fmt.Println("PERMANENT_INSTALL_RESULT=PASS_COMMITTED_DISABLED")
	fmt.Printf("MOD_NAME=%s\n", report.ModName)
	fmt.Printf("ARCHIVE_SHA256=%s\n", report.Archive.SHA256)
	fmt.Println("FORMAL_PROFILE_WRITE_ATTEMPTED=false")
	fmt.Println("MOD_ACTIVATION_ATTEMPTED=false")
	fmt.Println("FORMAL_MODLIST_UNCHANGED=true")
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	fmt.Println("MODOPS_V440_RC7_PERMANENT_INSTALL=PASS")
	return nil
}

func cmdV440PermanentUninstall(args []string) error {
	fs := flag.NewFlagSet("v440-permanent-uninstall", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	modName := fs.String("mod-name", "", "ModOps-owned disabled MOD name")
	confirm := fs.String("confirm", "", "exact confirmation string")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *confirm != modarchive.PermanentUninstallConfirm {
		return errors.New("exact --confirm UNINSTALL-V440-DISABLED-MOD is required")
	}
	if strings.TrimSpace(*modName) == "" {
		return errors.New("--mod-name is required")
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	prep, _, cleanup, err := prepareV440Archive(root, v440DefaultArchive(root))
	if err != nil {
		return err
	}
	defer cleanup()
	current, err := currentTargetForArchive(root, prep)
	if err != nil {
		return err
	}
	report, err := modarchive.RunPermanentUninstall(buildinfo.Version, current, *modName)
	if err != nil {
		return err
	}
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC7-Permanent-Uninstall-"+time.Now().Format("20060102-150405.000"))
	}
	tx, err := outputx.Begin(*out, "V440_RC7_PERMANENT_UNINSTALL")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "permanent-uninstall.json"), report); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Println("PERMANENT_UNINSTALL=PASS")
	fmt.Printf("MOD_NAME=%s\n", report.ModName)
	fmt.Println("FORMAL_PROFILE_WRITE_ATTEMPTED=false")
	fmt.Println("MOD_ACTIVATION_ATTEMPTED=false")
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	fmt.Println("MODOPS_V440_RC7_PERMANENT_UNINSTALL=PASS")
	return nil
}

func cmdV440PermanentRecover(args []string) error {
	fs := flag.NewFlagSet("v440-permanent-recover", flag.ContinueOnError)
	journal := fs.String("journal", "", "permanent transaction recovery journal")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if strings.TrimSpace(*journal) == "" {
		return errors.New("--journal is required")
	}
	base, err := permanentJournalBase()
	if err != nil {
		return err
	}
	absJournal, err := filepath.Abs(*journal)
	if err != nil {
		return err
	}
	absBase, err := filepath.Abs(base)
	if err != nil {
		return err
	}
	rel, err := filepath.Rel(absBase, absJournal)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(os.PathSeparator)) || filepath.IsAbs(rel) {
		return errors.New("recovery journal must be inside the canonical SkyrimModOpsTW transaction directory")
	}
	if !strings.EqualFold(filepath.Ext(absJournal), ".json") {
		return errors.New("recovery journal must be a .json file")
	}
	root := exeDir()
	accepted, err := rc5acceptance.ReadAcceptedTargetReport(root)
	if err != nil {
		return fmt.Errorf("accepted target for recovery: %w", err)
	}
	if strings.TrimSpace(accepted.ModsRoot) == "" {
		return errors.New("accepted target does not define canonical mods root")
	}
	if err := modarchive.RecoverPermanentJournal(absJournal, accepted.ModsRoot); err != nil {
		return err
	}
	fmt.Println("MODOPS_V440_RC7_PERMANENT_RECOVERY=PASS")
	return nil
}
