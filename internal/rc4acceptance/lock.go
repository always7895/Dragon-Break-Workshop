package rc4acceptance

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path/filepath"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/modarchive"
)

const (
	ParentFilename       = "Skyrim-ModOps-TW-v0.2.0-preview.4.4.0.rc.4-Desktop-test-Delivery.zip"
	ParentSize     int64 = 62756652
	ParentSHA256         = "EA733159102E27D9F4C6F01651BDF0EE67E39272622C364F4E0AC14B4FE822DC"

	AcceptanceFilename       = "ModOps-v440-RC4-Real-MO2-Canary-20260816-131532.783.zip"
	AcceptanceSize     int64 = 9850
	AcceptanceSHA256         = "9E4B026A298402DCE4683658E310A5C6ED862138427262A0FE4AAFF5FEA34E00"

	AcceptedRuntimeSHA256          = "426469193B522EFE631BA5E6BED10E519E06592AC3C8546456EEA4328455E284"
	AcceptedSourceSHA256           = "1EC9D86D882BAF36C17E9970585E9F5D364E1E728B34EFB86187C8D17556EB8C"
	AcceptedExecutableSHA256       = "A4B0A641C64EBF6CAE3B6EBCC43CDB60C55EE9744422350C12CA1773C1BCCD2D"
	AcceptedTransactionID          = "cf71e1dcdbd0"
	AcceptedFormalProfileDigest    = "0415628AB73C03A0A7E6A0B1544E3CE8836B5CF9B0438FDE372B8DD54FC8800A"
	AcceptedOverwriteDigest        = "C618818B9879FAD3DA663AA7449A7D278624FF7504022FCC58B84AA911E52BA7"
	AcceptedModsInventoryDigest    = "A0E8566005EB9F0D94D776A052EA48BE3CAEDD99B2C753F25213D81BCD6011FA"
	AcceptedSyntheticArchiveSHA256 = "C5B958481464A367086F3C958657D50517F9DC1F0A9464BA3D5F079BC7DB51AF"
)

type Result struct {
	Passed                    bool   `json:"passed"`
	ParentSHA256              string `json:"parent_sha256"`
	AcceptanceEvidenceSHA256  string `json:"acceptance_evidence_sha256"`
	TransactionResult         string `json:"transaction_result"`
	TransactionID             string `json:"transaction_id"`
	FormalProfileSHA256       string `json:"formal_profile_sha256"`
	OverwriteSHA256           string `json:"overwrite_sha256"`
	ModsTopLevelSHA256        string `json:"mods_top_level_sha256"`
	ArchiveSHA256             string `json:"archive_sha256"`
	ExactWriteSet             bool   `json:"exact_write_set"`
	RollbackSucceeded         bool   `json:"rollback_succeeded"`
	RecoveryJournalRemoved    bool   `json:"recovery_journal_removed"`
	PermanentInstallAttempted bool   `json:"permanent_install_attempted"`
	FormalProfileWrite        bool   `json:"formal_profile_write_attempted"`
	CloudCallsMade            bool   `json:"cloud_calls_made"`
}

func Verify(root string) (Result, error) {
	out := Result{ParentSHA256: ParentSHA256, AcceptanceEvidenceSHA256: AcceptanceSHA256}
	parent := filepath.Join(root, "parents", ParentFilename)
	if err := verifyFile(parent, ParentSize, ParentSHA256); err != nil {
		return out, fmt.Errorf("RC4 parent delivery: %w", err)
	}
	evidence := filepath.Join(root, "fixtures", "v440-rc4", "windows", AcceptanceFilename)
	if err := verifyFile(evidence, AcceptanceSize, AcceptanceSHA256); err != nil {
		return out, fmt.Errorf("RC4 Windows acceptance evidence: %w", err)
	}
	zr, err := zip.OpenReader(evidence)
	if err != nil {
		return out, err
	}
	defer zr.Close()
	files := map[string]*zip.File{}
	for _, f := range zr.File {
		files[strings.ReplaceAll(f.Name, "\\", "/")] = f
	}
	if err := verifyManifest(files, 4); err != nil {
		return out, err
	}
	var report modarchive.RealMO2CanaryReport
	if err := decode(files, "real-mo2-canary-transaction.json", &report); err != nil {
		return out, err
	}
	var accepted modarchive.TargetPreflightReport
	if err := decode(files, "accepted-rc2-target-preflight.json", &accepted); err != nil {
		return out, err
	}
	var plan modarchive.Plan
	if err := decode(files, "install-plan.json", &plan); err != nil {
		return out, err
	}

	if !report.Passed || report.TransactionResult != "PASS_ROLLED_BACK" || report.TransactionID != AcceptedTransactionID ||
		!report.TargetPreflightLockMatched || !report.PackageLocalArchiveOnly || !report.ExactMO2WriteSetMatch ||
		!report.SourceIdentityStable || !report.CanaryValidationPassed || !report.RollbackSucceeded ||
		!report.CanaryModRemoved || !report.CanaryProfileRemoved || !report.RecoveryJournalRemoved ||
		!report.FormalProfileUnchanged || !report.OverwriteUnchanged || !report.ModsTopLevelInventoryUnchanged ||
		!report.RealMO2WriteAttempted || report.RealMO2WriteScope != "DISPOSABLE_CANARY_ONLY" ||
		report.PermanentModInstallAttempted || report.FormalProfileWriteAttempted || report.CloudCallsMade {
		return out, errors.New("RC4 Windows acceptance report contract mismatch")
	}
	if report.BeforeFormalProfileSHA256 != AcceptedFormalProfileDigest || report.AfterFormalProfileSHA256 != AcceptedFormalProfileDigest ||
		report.BeforeOverwriteSHA256 != AcceptedOverwriteDigest || report.AfterOverwriteSHA256 != AcceptedOverwriteDigest ||
		report.BeforeModsTopLevelSHA256 != AcceptedModsInventoryDigest || report.AfterModsTopLevelSHA256 != AcceptedModsInventoryDigest {
		return out, errors.New("RC4 protected target digest mismatch")
	}
	if !strings.EqualFold(report.Archive.SHA256, AcceptedSyntheticArchiveSHA256) || !report.Archive.Stable {
		return out, errors.New("RC4 package-local archive identity mismatch")
	}
	if !modarchive.SameContentIdentity(report.Archive, accepted.Archive) || !modarchive.SameInstallPlan(report.InstallPlan, accepted.InstallPlan) ||
		!reflect.DeepEqual(plan, report.InstallPlan) {
		return out, errors.New("RC4 archive/install-plan acceptance mismatch")
	}
	if len(report.AllowedMO2Writes) == 0 || !reflect.DeepEqual(report.AllowedMO2Writes, report.ObservedMO2Writes) {
		return out, errors.New("RC4 exact MO2 write-set evidence mismatch")
	}
	if len(report.BlockedProcessesBefore) != 0 || len(report.BlockedProcessesAfter) != 0 {
		return out, errors.New("RC4 blocked process evidence mismatch")
	}

	out = Result{
		Passed: true, ParentSHA256: ParentSHA256, AcceptanceEvidenceSHA256: AcceptanceSHA256,
		TransactionResult: report.TransactionResult, TransactionID: report.TransactionID,
		FormalProfileSHA256: AcceptedFormalProfileDigest, OverwriteSHA256: AcceptedOverwriteDigest,
		ModsTopLevelSHA256: AcceptedModsInventoryDigest, ArchiveSHA256: AcceptedSyntheticArchiveSHA256,
		ExactWriteSet: report.ExactMO2WriteSetMatch, RollbackSucceeded: report.RollbackSucceeded,
		RecoveryJournalRemoved:    report.RecoveryJournalRemoved,
		PermanentInstallAttempted: report.PermanentModInstallAttempted,
		FormalProfileWrite:        report.FormalProfileWriteAttempted, CloudCallsMade: report.CloudCallsMade,
	}
	return out, nil
}

func ReadAcceptedReport(root string) (modarchive.RealMO2CanaryReport, error) {
	var report modarchive.RealMO2CanaryReport
	evidence := filepath.Join(root, "fixtures", "v440-rc4", "windows", AcceptanceFilename)
	raw, err := readNamed(evidence, "real-mo2-canary-transaction.json", 8<<20)
	if err != nil {
		return report, err
	}
	if err := json.Unmarshal(raw, &report); err != nil {
		return report, err
	}
	return report, nil
}

func verifyFile(path string, size int64, sha string) error {
	abs, info, err := filex.RequireRegular(path)
	if err != nil {
		return err
	}
	if info.Size() != size {
		return fmt.Errorf("size mismatch: got %d want %d", info.Size(), size)
	}
	got, err := hashx.File(abs)
	if err != nil {
		return err
	}
	if !strings.EqualFold(got, sha) {
		return fmt.Errorf("SHA-256 mismatch: %s", got)
	}
	return nil
}

func verifyManifest(files map[string]*zip.File, expected int) error {
	mf := files["ARTIFACT-MANIFEST.json"]
	if mf == nil {
		return errors.New("ARTIFACT-MANIFEST.json missing")
	}
	raw, err := readZip(mf, 1<<20)
	if err != nil {
		return err
	}
	var m struct {
		Files []struct {
			Path   string `json:"path"`
			SHA256 string `json:"sha256"`
			Size   int64  `json:"size"`
		} `json:"files"`
	}
	if err := json.Unmarshal(raw, &m); err != nil {
		return err
	}
	if len(m.Files) != expected {
		return fmt.Errorf("manifest entries=%d want=%d", len(m.Files), expected)
	}
	for _, e := range m.Files {
		f := files[e.Path]
		if f == nil {
			return fmt.Errorf("manifest missing %s", e.Path)
		}
		data, err := readZip(f, e.Size+1)
		if err != nil {
			return err
		}
		if int64(len(data)) != e.Size || !strings.EqualFold(hashx.Bytes(data), e.SHA256) {
			return fmt.Errorf("manifest mismatch: %s", e.Path)
		}
	}
	return nil
}

func decode(files map[string]*zip.File, name string, out any) error {
	f := files[name]
	if f == nil {
		return fmt.Errorf("missing %s", name)
	}
	raw, err := readZip(f, 8<<20)
	if err != nil {
		return err
	}
	return json.Unmarshal(raw, out)
}

func readNamed(path, name string, limit int64) ([]byte, error) {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return nil, err
	}
	defer zr.Close()
	for _, f := range zr.File {
		if strings.ReplaceAll(f.Name, "\\", "/") == name {
			return readZip(f, limit)
		}
	}
	return nil, fmt.Errorf("zip member missing: %s", name)
}

func readZip(f *zip.File, limit int64) ([]byte, error) {
	rc, err := f.Open()
	if err != nil {
		return nil, err
	}
	defer rc.Close()
	return io.ReadAll(io.LimitReader(rc, limit))
}
