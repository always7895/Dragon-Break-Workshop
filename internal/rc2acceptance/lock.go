package rc2acceptance

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/modarchive"
)

const (
	ParentFilename                 = "Skyrim-ModOps-TW-v0.2.0-preview.4.4.0.rc.2-Desktop-test-Delivery.zip"
	ParentSize               int64 = 31320899
	ParentSHA256                   = "A4D4219C454F1A678EECF6EB7E6BBC47ADCBC9E31197F5F08B89B5833A9CCF47"
	AcceptedWin64SHA256            = "17E87F0E17B0B3F6F7985B44DB8BB01D8806597EFAE33CF679C226808456EAAC"
	AcceptedSourceSHA256           = "DA784F5D3D94FDE2BA1164E12F6DD7B0953AE5054BD9B8CF011398C31369C389"
	AcceptedExecutableSHA256       = "3FA655BA2264235246BCB45D15A673B5D8D7E25273A1BA1D2A13D8B73D3D3F9B"

	TargetEvidenceFilename       = "ModOps-v440-RC2-Real-MO2-Target-Preflight-20260816-120129.400.zip"
	TargetEvidenceSize     int64 = 9397
	TargetEvidenceSHA256         = "230AAF2B6A5000F1A5B1D7384A5129B7B1D283DF96C0D1967D14125D25B44B7C"

	AcceptedGameRoot               = `E:\SteamLibrary\steamapps\common\Skyrim Special Edition`
	AcceptedMO2Root                = `E:\Modding\Skyrim\MO2`
	AcceptedProfileName            = "Skyrim CHT BFCO"
	AcceptedFormalProfileDigest    = "0415628AB73C03A0A7E6A0B1544E3CE8836B5CF9B0438FDE372B8DD54FC8800A"
	AcceptedOverwriteDigest        = "C618818B9879FAD3DA663AA7449A7D278624FF7504022FCC58B84AA911E52BA7"
	AcceptedModsInventoryDigest    = "A0E8566005EB9F0D94D776A052EA48BE3CAEDD99B2C753F25213D81BCD6011FA"
	AcceptedPreviewTransactionID   = "cf71e1dcdbd0"
	AcceptedSyntheticArchiveSHA256 = "C5B958481464A367086F3C958657D50517F9DC1F0A9464BA3D5F079BC7DB51AF"
)

type Result struct {
	Passed                      bool   `json:"passed"`
	ParentSHA256                string `json:"parent_sha256"`
	TargetEvidenceSHA256        string `json:"target_evidence_sha256"`
	FormalProfileSHA256         string `json:"formal_profile_sha256"`
	OverwriteSHA256             string `json:"overwrite_sha256"`
	ModsTopLevelInventorySHA256 string `json:"mods_top_level_inventory_sha256"`
	PreviewTransactionID        string `json:"preview_transaction_id"`
}

func Verify(root string) (Result, error) {
	var out Result
	parent := filepath.Join(root, "parents", ParentFilename)
	if err := verifyFile(parent, ParentSize, ParentSHA256); err != nil {
		return out, fmt.Errorf("RC2 parent delivery: %w", err)
	}
	evidence := filepath.Join(root, "fixtures", "v440-rc2", "windows", TargetEvidenceFilename)
	if err := verifyFile(evidence, TargetEvidenceSize, TargetEvidenceSHA256); err != nil {
		return out, fmt.Errorf("RC2 target evidence: %w", err)
	}
	if err := verifyArtifactManifest(evidence); err != nil {
		return out, fmt.Errorf("RC2 target evidence manifest: %w", err)
	}
	report, err := ReadAcceptedTargetReport(root)
	if err != nil {
		return out, err
	}
	if !report.Passed || report.RealMO2WriteAttempted || report.PermanentModInstallAttempted || report.FormalProfileWriteAttempted || report.CloudCallsMade || report.WriteTransactionAvailable {
		return out, errors.New("RC2 target evidence top-level read-only contract mismatch")
	}
	if !strings.EqualFold(report.GameRoot, AcceptedGameRoot) || !strings.EqualFold(report.MO2Root, AcceptedMO2Root) || report.ProfileName != AcceptedProfileName {
		return out, errors.New("RC2 target identity mismatch")
	}
	if report.FormalProfileSnapshot.Digest != AcceptedFormalProfileDigest || report.OverwriteSnapshot.Digest != AcceptedOverwriteDigest || report.ModsTopLevelInventory.Digest != AcceptedModsInventoryDigest {
		return out, errors.New("RC2 target snapshot digest mismatch")
	}
	if report.PreviewTransactionID != AcceptedPreviewTransactionID || !report.PlannedCanaryModAbsent || !report.PlannedCanaryProfileAbsent {
		return out, errors.New("RC2 planned canary identity/absence mismatch")
	}
	if !report.ProcessInventory.Evaluated || len(report.ProcessInventory.ActiveBlocked) != 0 {
		return out, errors.New("RC2 process inventory acceptance mismatch")
	}
	if !strings.EqualFold(report.Archive.SHA256, AcceptedSyntheticArchiveSHA256) || !report.Archive.Stable {
		return out, errors.New("RC2 package-local archive identity mismatch")
	}
	out = Result{
		Passed: true, ParentSHA256: ParentSHA256, TargetEvidenceSHA256: TargetEvidenceSHA256,
		FormalProfileSHA256: AcceptedFormalProfileDigest, OverwriteSHA256: AcceptedOverwriteDigest,
		ModsTopLevelInventorySHA256: AcceptedModsInventoryDigest, PreviewTransactionID: AcceptedPreviewTransactionID,
	}
	return out, nil
}

func ReadAcceptedTargetReport(root string) (modarchive.TargetPreflightReport, error) {
	var report modarchive.TargetPreflightReport
	evidence := filepath.Join(root, "fixtures", "v440-rc2", "windows", TargetEvidenceFilename)
	raw, err := readNamed(evidence, "real-mo2-target-preflight.json", 8<<20)
	if err != nil {
		return report, err
	}
	if err := json.Unmarshal(raw, &report); err != nil {
		return report, err
	}
	return report, nil
}

func verifyFile(path string, size int64, expected string) error {
	abs, info, err := filex.RequireRegular(path)
	if err != nil {
		return err
	}
	if info.Size() != size {
		return fmt.Errorf("size mismatch: got %d want %d", info.Size(), size)
	}
	h, err := hashx.File(abs)
	if err != nil {
		return err
	}
	if !strings.EqualFold(h, expected) {
		return fmt.Errorf("SHA-256 mismatch: %s", h)
	}
	return nil
}

func verifyArtifactManifest(path string) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	files := map[string]*zip.File{}
	for _, f := range zr.File {
		files[strings.ReplaceAll(f.Name, "\\", "/")] = f
	}
	mf := files["ARTIFACT-MANIFEST.json"]
	if mf == nil {
		return errors.New("ARTIFACT-MANIFEST.json missing")
	}
	raw, err := readZip(mf, 1<<20)
	if err != nil {
		return err
	}
	var man struct {
		Files []struct {
			Path   string `json:"path"`
			SHA256 string `json:"sha256"`
			Size   int64  `json:"size"`
		} `json:"files"`
	}
	if err := json.Unmarshal(raw, &man); err != nil {
		return err
	}
	if len(man.Files) != 4 {
		return fmt.Errorf("target evidence manifest expected 4 files, got %d", len(man.Files))
	}
	for _, e := range man.Files {
		f := files[e.Path]
		if f == nil {
			return fmt.Errorf("manifest file missing: %s", e.Path)
		}
		data, err := readZip(f, e.Size+1)
		if err != nil {
			return err
		}
		if int64(len(data)) != e.Size {
			return fmt.Errorf("manifest size mismatch: %s", e.Path)
		}
		if !strings.EqualFold(hashx.Bytes(data), e.SHA256) {
			return fmt.Errorf("manifest hash mismatch: %s", e.Path)
		}
	}
	return nil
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
