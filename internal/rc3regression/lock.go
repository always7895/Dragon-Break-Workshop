package rc3regression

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
	RC3DeliveryFilename       = "Skyrim-ModOps-TW-v0.2.0-preview.4.4.0.rc.3-Desktop-test-Delivery.zip"
	RC3DeliverySize     int64 = 62719566
	RC3DeliverySHA256         = "4D81C8CC8B8A4421A0CAF107C374D889DDFD88909CA8FC9C38FE9CE2D3D8B432"

	FailureFilename       = "ModOps-v440-RC3-Real-MO2-Canary-20260816-125040.007.zip"
	FailureSize     int64 = 9394
	FailureSHA256         = "509BD08393123F962E6EFC5B1F7B7F6BA1DA810ECD4611DE3F7841A86C36DBDD"
)

type Result struct {
	Passed                bool   `json:"passed"`
	Classification        string `json:"classification"`
	FailureSHA256         string `json:"failure_sha256"`
	RC3DeliverySHA256     string `json:"rc3_delivery_sha256"`
	ContentIdentityEqual  bool   `json:"content_identity_equal"`
	ArchivePathDifferent  bool   `json:"archive_path_different"`
	ArchiveMTimeDifferent bool   `json:"archive_mtime_different"`
	InstallPlanEqual      bool   `json:"install_plan_equal"`
	FailedBeforeMO2Write  bool   `json:"failed_before_mo2_write"`
}

func Verify(root string) (Result, error) {
	out := Result{FailureSHA256: FailureSHA256, RC3DeliverySHA256: RC3DeliverySHA256}
	path := filepath.Join(root, "fixtures", "v440-rc3", "windows", FailureFilename)
	if err := verifyFile(path, FailureSize, FailureSHA256); err != nil {
		return out, err
	}
	zr, err := zip.OpenReader(path)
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
	var failed modarchive.RealMO2CanaryReport
	if err := decode(files, "real-mo2-canary-transaction.json", &failed); err != nil {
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
	if failed.Passed || failed.TargetPreflightLockMatched || failed.RealMO2WriteAttempted || failed.PermanentModInstallAttempted || failed.FormalProfileWriteAttempted || failed.CloudCallsMade {
		return out, errors.New("RC3 failure artifact does not prove fail-closed before MO2 write")
	}
	out.ContentIdentityEqual = modarchive.SameContentIdentity(failed.Archive, accepted.Archive)
	out.ArchivePathDifferent = !strings.EqualFold(filepath.Clean(failed.Archive.Path), filepath.Clean(accepted.Archive.Path))
	out.ArchiveMTimeDifferent = failed.Archive.ModTimeUnixNano != accepted.Archive.ModTimeUnixNano
	out.InstallPlanEqual = reflect.DeepEqual(plan, accepted.InstallPlan) && modarchive.SameInstallPlan(failed.InstallPlan, accepted.InstallPlan)
	out.FailedBeforeMO2Write = !failed.RealMO2WriteAttempted
	if !accepted.Passed || !out.ContentIdentityEqual || !out.ArchivePathDifferent || !out.ArchiveMTimeDifferent || !out.InstallPlanEqual || !out.FailedBeforeMO2Write {
		return out, errors.New("RC3 false-drift regression fixture contract mismatch")
	}
	out.Passed = true
	out.Classification = "EPHEMERAL_ARCHIVE_PATH_AND_MTIME_FALSE_DRIFT"
	return out, nil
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

func decode(files map[string]*zip.File, name string, out any) error {
	f := files[name]
	if f == nil {
		return fmt.Errorf("missing %s", name)
	}
	rc, err := f.Open()
	if err != nil {
		return err
	}
	defer rc.Close()
	raw, err := io.ReadAll(io.LimitReader(rc, 8<<20))
	if err != nil {
		return err
	}
	return json.Unmarshal(raw, out)
}

func verifyManifest(files map[string]*zip.File, expected int) error {
	mf := files["ARTIFACT-MANIFEST.json"]
	if mf == nil {
		return errors.New("ARTIFACT-MANIFEST.json missing")
	}
	rc, err := mf.Open()
	if err != nil {
		return err
	}
	raw, err := io.ReadAll(io.LimitReader(rc, 1<<20))
	rc.Close()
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
		rc, err := f.Open()
		if err != nil {
			return err
		}
		data, err := io.ReadAll(io.LimitReader(rc, e.Size+1))
		rc.Close()
		if err != nil {
			return err
		}
		if int64(len(data)) != e.Size || !strings.EqualFold(hashx.Bytes(data), e.SHA256) {
			return fmt.Errorf("manifest mismatch: %s", e.Path)
		}
	}
	return nil
}
