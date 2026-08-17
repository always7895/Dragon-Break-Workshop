package v450rc3acceptance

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

	"skyrimmodops/supervisor/internal/activation"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const maxEvidenceMemberBytes = 16 * 1024 * 1024

type ArtifactLock struct {
	Filename     string `json:"filename"`
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
}

type Expected struct {
	ReportMember            string `json:"report_member"`
	ReportSHA256            string `json:"report_sha256"`
	Passed                  bool   `json:"passed"`
	QualificationModName    string `json:"qualification_mod_name"`
	ProspectiveModlistEntry string `json:"prospective_modlist_entry"`
	ModlistSHA256           string `json:"modlist_sha256"`
	ModlistEntries          int    `json:"modlist_entries"`
	ModlistForeignEntries   int    `json:"modlist_foreign_entries"`
	FormalProfileSHA256     string `json:"formal_profile_sha256"`
	OverwriteSHA256         string `json:"overwrite_sha256"`
	ModsInventorySHA256     string `json:"mods_inventory_sha256"`
	LootCLISHA256           string `json:"lootcli_sha256"`
	LiblootSHA256           string `json:"libloot_sha256"`
	Qt6CoreSHA256           string `json:"qt6core_sha256"`
}

type Lock struct {
	SchemaVersion                string       `json:"schema_version"`
	AcceptedCandidate            string       `json:"accepted_candidate"`
	Classification               string       `json:"classification"`
	Evidence                     ArtifactLock `json:"evidence"`
	Expected                     Expected     `json:"expected"`
	FormalProfileWriteAuthorized bool         `json:"formal_profile_write_authorized"`
	ModActivationAuthorized      bool         `json:"mod_activation_authorized"`
	LootCandidateSortAuthorized  bool         `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized     bool         `json:"load_order_apply_authorized"`
}

type manifestEntry struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
	Size   int64  `json:"size"`
}
type artifactManifest struct {
	Files []manifestEntry `json:"files"`
}

type Result struct {
	Passed                    bool   `json:"passed"`
	Classification            string `json:"classification"`
	AcceptedCandidate         string `json:"accepted_candidate"`
	EvidenceSHA256            string `json:"evidence_sha256"`
	EvidenceSizeBytes         int64  `json:"evidence_size_bytes"`
	ManifestFilesVerified     int    `json:"manifest_files_verified"`
	ModlistEntries            int    `json:"modlist_entries"`
	ForeignEntries            int    `json:"foreign_entries"`
	ProtectedTargetsUnchanged bool   `json:"protected_targets_unchanged"`
	LootBridgeIdentityMatched bool   `json:"loot_bridge_identity_matched"`
	FailedWritesAttempted     bool   `json:"failed_writes_attempted"`
}

func Verify(root string) (Result, activation.Report, error) {
	var lock Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc3-windows-acceptance-lock.json"), 1024*1024, &lock, true); err != nil {
		return Result{}, activation.Report{}, err
	}
	if lock.SchemaVersion != "modops.v450-rc3-windows-acceptance-lock.v1" || lock.AcceptedCandidate != "0.2.0-preview.4.5.0.rc.3" || lock.Classification != "WINDOWS_ACTIVATION_TARGET_PREFLIGHT_PASS" {
		return Result{}, activation.Report{}, errors.New("v4.5.0 RC3 acceptance lock identity mismatch")
	}
	if lock.FormalProfileWriteAuthorized || lock.ModActivationAuthorized || lock.LootCandidateSortAuthorized || lock.LoadOrderApplyAuthorized {
		return Result{}, activation.Report{}, errors.New("v4.5.0 RC3 acceptance capability boundary mismatch")
	}
	rel := filepath.ToSlash(filepath.Clean(lock.Evidence.RelativePath))
	if filepath.IsAbs(lock.Evidence.RelativePath) || strings.Contains(rel, "../") || filepath.Base(lock.Evidence.RelativePath) != lock.Evidence.Filename {
		return Result{}, activation.Report{}, errors.New("RC3 acceptance evidence path is not package-local")
	}
	path := filepath.Join(root, filepath.FromSlash(rel))
	info, err := os.Stat(path)
	if err != nil {
		return Result{}, activation.Report{}, err
	}
	if !info.Mode().IsRegular() || info.Size() != lock.Evidence.SizeBytes {
		return Result{}, activation.Report{}, errors.New("RC3 acceptance evidence size/type mismatch")
	}
	h, err := hashx.FileStable(path, 3)
	if err != nil {
		return Result{}, activation.Report{}, err
	}
	if !strings.EqualFold(h.SHA256, lock.Evidence.SHA256) {
		return Result{}, activation.Report{}, errors.New("RC3 acceptance evidence SHA-256 mismatch")
	}

	zr, err := zip.OpenReader(path)
	if err != nil {
		return Result{}, activation.Report{}, err
	}
	defer zr.Close()
	content := map[string][]byte{}
	seen := map[string]string{}
	for _, f := range zr.File {
		if f.FileInfo().IsDir() {
			continue
		}
		name := filepath.ToSlash(f.Name)
		if strings.Contains(name, "../") || strings.HasPrefix(name, "/") || strings.Contains(name, ":") {
			return Result{}, activation.Report{}, fmt.Errorf("unsafe RC3 acceptance evidence member: %s", name)
		}
		key := strings.ToLower(name)
		if prior, ok := seen[key]; ok {
			return Result{}, activation.Report{}, fmt.Errorf("duplicate RC3 evidence members: %s / %s", prior, name)
		}
		seen[key] = name
		if f.UncompressedSize64 > maxEvidenceMemberBytes {
			return Result{}, activation.Report{}, fmt.Errorf("oversized RC3 evidence member: %s", name)
		}
		rc, e := f.Open()
		if e != nil {
			return Result{}, activation.Report{}, e
		}
		b, e := io.ReadAll(io.LimitReader(rc, maxEvidenceMemberBytes+1))
		ce := rc.Close()
		if e != nil {
			return Result{}, activation.Report{}, e
		}
		if ce != nil {
			return Result{}, activation.Report{}, ce
		}
		if len(b) > maxEvidenceMemberBytes {
			return Result{}, activation.Report{}, fmt.Errorf("oversized RC3 evidence member after read: %s", name)
		}
		content[name] = b
	}
	for _, req := range []string{"ARTIFACT-MANIFEST.json", "activation-target-preflight.json", "activation-target-preflight.md", "loot-bridge-lock.json", "v440-final-parent.json"} {
		if _, ok := content[req]; !ok {
			return Result{}, activation.Report{}, fmt.Errorf("missing RC3 evidence member: %s", req)
		}
	}
	var mf artifactManifest
	if err := json.Unmarshal(content["ARTIFACT-MANIFEST.json"], &mf); err != nil {
		return Result{}, activation.Report{}, err
	}
	if len(mf.Files) != 4 {
		return Result{}, activation.Report{}, errors.New("RC3 artifact manifest entry count mismatch")
	}
	paths := make([]string, 0, len(mf.Files))
	for _, e := range mf.Files {
		b, ok := content[e.Path]
		if !ok {
			return Result{}, activation.Report{}, fmt.Errorf("manifest payload missing: %s", e.Path)
		}
		if int64(len(b)) != e.Size || !strings.EqualFold(hashx.Bytes(b), e.SHA256) {
			return Result{}, activation.Report{}, fmt.Errorf("manifest payload identity mismatch: %s", e.Path)
		}
		paths = append(paths, e.Path)
	}
	sort.Strings(paths)
	rb := content[lock.Expected.ReportMember]
	if !strings.EqualFold(hashx.Bytes(rb), lock.Expected.ReportSHA256) {
		return Result{}, activation.Report{}, errors.New("RC3 accepted report SHA-256 mismatch")
	}
	var report activation.Report
	if err := json.Unmarshal(rb, &report); err != nil {
		return Result{}, activation.Report{}, err
	}
	if report.Version != lock.AcceptedCandidate || report.Passed != lock.Expected.Passed || !report.Passed || !report.QualificationModAbsent || !report.ProspectiveModlistEntryAbsent || !report.ProtectedTargetsUnchanged || report.RealMO2WriteAttempted || report.FormalProfileWriteAttempted || report.ModActivationAttempted || report.CloudCallsMade {
		return Result{}, activation.Report{}, errors.New("RC3 accepted report safety/identity mismatch")
	}
	if report.QualificationModName != lock.Expected.QualificationModName || report.ProspectiveModlistEntry != lock.Expected.ProspectiveModlistEntry || !strings.EqualFold(report.Modlist.SHA256, lock.Expected.ModlistSHA256) || report.Modlist.EntryCount != lock.Expected.ModlistEntries || report.Modlist.ForeignCount != lock.Expected.ModlistForeignEntries || len(report.Modlist.ParseProblems) != 0 || len(report.Modlist.DuplicateNames) != 0 {
		return Result{}, activation.Report{}, errors.New("RC3 accepted modlist semantics mismatch")
	}
	if report.BeforeTarget.FormalProfileSnapshot.Digest != lock.Expected.FormalProfileSHA256 || report.AfterTarget.FormalProfileSnapshot.Digest != lock.Expected.FormalProfileSHA256 || report.BeforeTarget.OverwriteSnapshot.Digest != lock.Expected.OverwriteSHA256 || report.AfterTarget.OverwriteSnapshot.Digest != lock.Expected.OverwriteSHA256 || report.BeforeTarget.ModsTopLevelInventory.Digest != lock.Expected.ModsInventorySHA256 || report.AfterTarget.ModsTopLevelInventory.Digest != lock.Expected.ModsInventorySHA256 {
		return Result{}, activation.Report{}, errors.New("RC3 accepted protected-target digest mismatch")
	}
	lootOK := report.LootBridge.Passed && strings.EqualFold(report.LootBridge.LootCLI.SHA256, lock.Expected.LootCLISHA256) && strings.EqualFold(report.LootBridge.Libloot.SHA256, lock.Expected.LiblootSHA256) && strings.EqualFold(report.LootBridge.Qt6Core.SHA256, lock.Expected.Qt6CoreSHA256) && report.LootBridge.PluginListOutputPathString && !report.LootBridge.CandidateSortExecuted && !report.LootBridge.LoadOrderApplied
	if !lootOK {
		return Result{}, activation.Report{}, errors.New("RC3 accepted LOOT bridge identity mismatch")
	}
	out := Result{Passed: true, Classification: lock.Classification, AcceptedCandidate: lock.AcceptedCandidate, EvidenceSHA256: strings.ToUpper(h.SHA256), EvidenceSizeBytes: info.Size(), ManifestFilesVerified: len(mf.Files), ModlistEntries: report.Modlist.EntryCount, ForeignEntries: report.Modlist.ForeignCount, ProtectedTargetsUnchanged: true, LootBridgeIdentityMatched: true, FailedWritesAttempted: false}
	return out, report, nil
}
