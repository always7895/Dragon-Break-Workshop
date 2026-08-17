package v450rc2failure

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const maxEvidenceFileBytes = 2 * 1024 * 1024

type ArtifactLock struct {
	Filename     string `json:"filename"`
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
}
type Lock struct {
	SchemaVersion                 string       `json:"schema_version"`
	FailedCandidate               string       `json:"failed_candidate"`
	Classification                string       `json:"classification"`
	Evidence                      ArtifactLock `json:"evidence"`
	ExpectedReportMember          string       `json:"expected_report_member"`
	ExpectedReportSHA256          string       `json:"expected_report_sha256"`
	ExpectedParseProblems         []string     `json:"expected_parse_problems"`
	BeforeTargetPassed            bool         `json:"before_target_passed"`
	QualificationModAbsent        bool         `json:"qualification_mod_absent"`
	ProspectiveModlistEntryAbsent bool         `json:"prospective_modlist_entry_absent"`
	LootBridgeNotReached          bool         `json:"loot_bridge_not_reached"`
	RealMO2WriteAttempted         bool         `json:"real_mo2_write_attempted"`
	FormalProfileWriteAttempted   bool         `json:"formal_profile_write_attempted"`
	ModActivationAttempted        bool         `json:"mod_activation_attempted"`
	CloudCallsMade                bool         `json:"cloud_calls_made"`
	RC2RerunProhibited            bool         `json:"rc2_rerun_prohibited"`
}
type manifestEntry struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
	Size   int64  `json:"size"`
}
type artifactManifest struct {
	Files []manifestEntry `json:"files"`
}
type listStats struct {
	ParseProblems []string `json:"parse_problems"`
}
type lootBridge struct {
	Passed  bool `json:"passed"`
	LootCLI struct {
		Path string `json:"path"`
	} `json:"lootcli"`
	Libloot struct {
		Path string `json:"path"`
	} `json:"libloot"`
	Qt6Core struct {
		Path string `json:"path"`
	} `json:"qt6core"`
}
type report struct {
	Version      string     `json:"version"`
	Passed       bool       `json:"passed"`
	Modlist      listStats  `json:"modlist"`
	LootBridge   lootBridge `json:"loot_bridge"`
	BeforeTarget struct {
		Passed bool `json:"passed"`
	} `json:"before_target"`
	QualificationModAbsent        bool `json:"qualification_mod_absent"`
	ProspectiveModlistEntryAbsent bool `json:"prospective_modlist_entry_absent"`
	RealMO2WriteAttempted         bool `json:"real_mo2_write_attempted"`
	FormalProfileWriteAttempted   bool `json:"formal_profile_write_attempted"`
	ModActivationAttempted        bool `json:"mod_activation_attempted"`
	CloudCallsMade                bool `json:"cloud_calls_made"`
}
type Result struct {
	Passed                 bool   `json:"passed"`
	Classification         string `json:"classification"`
	EvidenceSHA256         string `json:"evidence_sha256"`
	EvidenceSizeBytes      int64  `json:"evidence_size_bytes"`
	ParseProblems          int    `json:"parse_problems"`
	BeforeTargetPassed     bool   `json:"before_target_passed"`
	FailedBeforeLootBridge bool   `json:"failed_before_loot_bridge"`
	FailedBeforeMO2Write   bool   `json:"failed_before_mo2_write"`
	RC2RerunProhibited     bool   `json:"rc2_rerun_prohibited"`
}

func Verify(root string) (Result, error) {
	var lock Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc2-target-preflight-failure-lock.json"), 1024*1024, &lock, true); err != nil {
		return Result{}, err
	}
	if lock.SchemaVersion != "modops.v450-rc2-target-preflight-failure-regression-lock.v1" || lock.FailedCandidate != "0.2.0-preview.4.5.0.rc.2" || lock.Classification != "RC2_MODLIST_PREFIX_GRAMMAR_TOO_NARROW_FOR_OFFICIAL_MO2" {
		return Result{}, errors.New("v4.5.0 RC2 failure lock identity mismatch")
	}
	if !lock.RC2RerunProhibited || lock.RealMO2WriteAttempted || lock.FormalProfileWriteAttempted || lock.ModActivationAttempted || lock.CloudCallsMade || !lock.BeforeTargetPassed || !lock.QualificationModAbsent || !lock.ProspectiveModlistEntryAbsent || !lock.LootBridgeNotReached {
		return Result{}, errors.New("v4.5.0 RC2 failure safety boundary mismatch")
	}
	if filepath.IsAbs(lock.Evidence.RelativePath) || filepath.Base(lock.Evidence.RelativePath) != lock.Evidence.Filename || strings.Contains(filepath.ToSlash(filepath.Clean(lock.Evidence.RelativePath)), "../") {
		return Result{}, errors.New("RC2 evidence path is not package-local")
	}
	evidencePath := filepath.Join(root, filepath.FromSlash(lock.Evidence.RelativePath))
	info, err := os.Stat(evidencePath)
	if err != nil {
		return Result{}, err
	}
	if !info.Mode().IsRegular() || info.Size() != lock.Evidence.SizeBytes {
		return Result{}, errors.New("RC2 evidence size/type mismatch")
	}
	h, err := hashx.FileStable(evidencePath, 3)
	if err != nil {
		return Result{}, err
	}
	if !strings.EqualFold(h.SHA256, lock.Evidence.SHA256) {
		return Result{}, errors.New("RC2 evidence SHA-256 mismatch")
	}
	zr, err := zip.OpenReader(evidencePath)
	if err != nil {
		return Result{}, err
	}
	defer zr.Close()
	content := map[string][]byte{}
	seen := map[string]bool{}
	for _, f := range zr.File {
		if f.FileInfo().IsDir() {
			continue
		}
		if seen[strings.ToLower(f.Name)] {
			return Result{}, fmt.Errorf("duplicate RC2 evidence member: %s", f.Name)
		}
		seen[strings.ToLower(f.Name)] = true
		if f.UncompressedSize64 > maxEvidenceFileBytes {
			return Result{}, fmt.Errorf("oversized RC2 evidence member: %s", f.Name)
		}
		rc, e := f.Open()
		if e != nil {
			return Result{}, e
		}
		b, e := io.ReadAll(io.LimitReader(rc, maxEvidenceFileBytes+1))
		rc.Close()
		if e != nil {
			return Result{}, e
		}
		if len(b) > maxEvidenceFileBytes {
			return Result{}, fmt.Errorf("oversized RC2 evidence member after read: %s", f.Name)
		}
		content[f.Name] = b
	}
	for _, req := range []string{"ARTIFACT-MANIFEST.json", "activation-target-preflight.json", "activation-target-preflight.md", "loot-bridge-lock.json", "v440-final-parent.json"} {
		if _, ok := content[req]; !ok {
			return Result{}, fmt.Errorf("missing RC2 evidence member: %s", req)
		}
	}
	var mf artifactManifest
	if err := json.Unmarshal(content["ARTIFACT-MANIFEST.json"], &mf); err != nil {
		return Result{}, err
	}
	if len(mf.Files) != 4 {
		return Result{}, errors.New("RC2 artifact manifest entry count mismatch")
	}
	paths := make([]string, 0, len(mf.Files))
	for _, e := range mf.Files {
		b, ok := content[e.Path]
		if !ok {
			return Result{}, fmt.Errorf("manifest payload missing: %s", e.Path)
		}
		if int64(len(b)) != e.Size {
			return Result{}, fmt.Errorf("manifest payload size mismatch: %s", e.Path)
		}
		if !strings.EqualFold(hashx.Bytes(b), e.SHA256) {
			return Result{}, fmt.Errorf("manifest payload hash mismatch: %s", e.Path)
		}
		paths = append(paths, e.Path)
	}
	sort.Strings(paths)
	reportBytes := content[lock.ExpectedReportMember]
	if !strings.EqualFold(hashx.Bytes(reportBytes), lock.ExpectedReportSHA256) {
		return Result{}, errors.New("RC2 report payload SHA-256 mismatch")
	}
	var r report
	if err := json.Unmarshal(reportBytes, &r); err != nil {
		return Result{}, err
	}
	if r.Version != lock.FailedCandidate || r.Passed || r.BeforeTarget.Passed != lock.BeforeTargetPassed || r.QualificationModAbsent != lock.QualificationModAbsent || r.ProspectiveModlistEntryAbsent != lock.ProspectiveModlistEntryAbsent {
		return Result{}, errors.New("RC2 report target/failure identity mismatch")
	}
	if len(r.Modlist.ParseProblems) != len(lock.ExpectedParseProblems) {
		return Result{}, errors.New("RC2 modlist parse problem count mismatch")
	}
	for i, want := range lock.ExpectedParseProblems {
		if r.Modlist.ParseProblems[i] != want {
			return Result{}, fmt.Errorf("RC2 parse problem mismatch at %d", i)
		}
	}
	failedBeforeLoot := !r.LootBridge.Passed && r.LootBridge.LootCLI.Path == "" && r.LootBridge.Libloot.Path == "" && r.LootBridge.Qt6Core.Path == ""
	failedBeforeWrite := !r.RealMO2WriteAttempted && !r.FormalProfileWriteAttempted && !r.ModActivationAttempted && !r.CloudCallsMade
	if !failedBeforeLoot || !failedBeforeWrite {
		return Result{}, errors.New("RC2 evidence no longer proves fail-closed pre-write classification")
	}
	return Result{Passed: true, Classification: lock.Classification, EvidenceSHA256: strings.ToUpper(h.SHA256), EvidenceSizeBytes: info.Size(), ParseProblems: len(r.Modlist.ParseProblems), BeforeTargetPassed: r.BeforeTarget.Passed, FailedBeforeLootBridge: failedBeforeLoot, FailedBeforeMO2Write: failedBeforeWrite, RC2RerunProhibited: true}, nil
}
