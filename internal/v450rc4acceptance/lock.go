package v450rc4acceptance

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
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
	ReportMember              string `json:"report_member"`
	ReportSHA256              string `json:"report_sha256"`
	Passed                    bool   `json:"passed"`
	TransactionResult         string `json:"transaction_result"`
	TransactionID             string `json:"transaction_id"`
	AcceptedRC3EvidenceSHA256 string `json:"accepted_rc3_evidence_sha256"`
	AllowedWriteCount         int    `json:"allowed_write_count"`
	ObservedWriteCount        int    `json:"observed_write_count"`
	DisposableModlistEntries  int    `json:"disposable_modlist_entries"`
	DisposableModlistEnabled  int    `json:"disposable_modlist_enabled"`
	DisposableModlistDisabled int    `json:"disposable_modlist_disabled"`
	DisposableModlistForeign  int    `json:"disposable_modlist_foreign"`
	FormalProfileSHA256       string `json:"formal_profile_sha256"`
	OverwriteSHA256           string `json:"overwrite_sha256"`
	ModsInventorySHA256       string `json:"mods_inventory_sha256"`
	LootCLISHA256             string `json:"lootcli_sha256"`
	LiblootSHA256             string `json:"libloot_sha256"`
	Qt6CoreSHA256             string `json:"qt6core_sha256"`
}

type Lock struct {
	SchemaVersion                     string       `json:"schema_version"`
	AcceptedCandidate                 string       `json:"accepted_candidate"`
	Classification                    string       `json:"classification"`
	Evidence                          ArtifactLock `json:"evidence"`
	Expected                          Expected     `json:"expected"`
	FormalProfileWriteAuthorized      bool         `json:"formal_profile_write_authorized"`
	ProductionModActivationAuthorized bool         `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized       bool         `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized          bool         `json:"load_order_apply_authorized"`
	CloudCallsAuthorized              bool         `json:"cloud_calls_authorized"`
}

type manifestEntry struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
	Size   int64  `json:"size"`
}
type artifactManifest struct {
	SchemaVersion string          `json:"schema_version"`
	Product       string          `json:"product"`
	Version       string          `json:"version"`
	Kind          string          `json:"kind"`
	Files         []manifestEntry `json:"files"`
}

type Result struct {
	Passed                         bool   `json:"passed"`
	Classification                 string `json:"classification"`
	AcceptedCandidate              string `json:"accepted_candidate"`
	EvidenceSHA256                 string `json:"evidence_sha256"`
	EvidenceSizeBytes              int64  `json:"evidence_size_bytes"`
	ManifestFilesVerified          int    `json:"manifest_files_verified"`
	TransactionID                  string `json:"transaction_id"`
	AllowedWriteCount              int    `json:"allowed_write_count"`
	ObservedWriteCount             int    `json:"observed_write_count"`
	DisposableModlistEntries       int    `json:"disposable_modlist_entries"`
	DisposableModlistForeign       int    `json:"disposable_modlist_foreign"`
	ExactWriteSet                  bool   `json:"exact_write_set"`
	RollbackComplete               bool   `json:"rollback_complete"`
	ProtectedTargetsUnchanged      bool   `json:"protected_targets_unchanged"`
	ProductionActivationAuthorized bool   `json:"production_activation_authorized"`
}

func Verify(root string) (Result, activation.QualificationReport, activation.Report, error) {
	var lock Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc4-windows-acceptance-lock.json"), 1024*1024, &lock, true); err != nil {
		return Result{}, activation.QualificationReport{}, activation.Report{}, err
	}
	if lock.SchemaVersion != "modops.v450-rc4-windows-acceptance-lock.v1" || lock.AcceptedCandidate != "0.2.0-preview.4.5.0.rc.4" || lock.Classification != "WINDOWS_ISOLATED_ACTIVATION_QUALIFICATION_PASS" {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("v4.5.0 RC4 acceptance lock identity mismatch")
	}
	if lock.FormalProfileWriteAuthorized || lock.ProductionModActivationAuthorized || lock.LootCandidateSortAuthorized || lock.LoadOrderApplyAuthorized || lock.CloudCallsAuthorized {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("v4.5.0 RC4 acceptance capability boundary mismatch")
	}
	rel := filepath.ToSlash(filepath.Clean(lock.Evidence.RelativePath))
	if filepath.IsAbs(lock.Evidence.RelativePath) || strings.Contains(rel, "../") || filepath.Base(lock.Evidence.RelativePath) != lock.Evidence.Filename {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 acceptance evidence path is not package-local")
	}
	path := filepath.Join(root, filepath.FromSlash(rel))
	info, err := os.Stat(path)
	if err != nil {
		return Result{}, activation.QualificationReport{}, activation.Report{}, err
	}
	if !info.Mode().IsRegular() || info.Size() != lock.Evidence.SizeBytes {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 acceptance evidence size/type mismatch")
	}
	h, err := hashx.FileStable(path, 3)
	if err != nil {
		return Result{}, activation.QualificationReport{}, activation.Report{}, err
	}
	if !strings.EqualFold(h.SHA256, lock.Evidence.SHA256) {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 acceptance evidence SHA-256 mismatch")
	}

	zr, err := zip.OpenReader(path)
	if err != nil {
		return Result{}, activation.QualificationReport{}, activation.Report{}, err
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
			return Result{}, activation.QualificationReport{}, activation.Report{}, fmt.Errorf("unsafe RC4 acceptance evidence member: %s", name)
		}
		key := strings.ToLower(name)
		if prior, ok := seen[key]; ok {
			return Result{}, activation.QualificationReport{}, activation.Report{}, fmt.Errorf("duplicate RC4 evidence members: %s / %s", prior, name)
		}
		seen[key] = name
		if f.UncompressedSize64 > maxEvidenceMemberBytes {
			return Result{}, activation.QualificationReport{}, activation.Report{}, fmt.Errorf("oversized RC4 evidence member: %s", name)
		}
		rc, e := f.Open()
		if e != nil {
			return Result{}, activation.QualificationReport{}, activation.Report{}, e
		}
		b, e := io.ReadAll(io.LimitReader(rc, maxEvidenceMemberBytes+1))
		ce := rc.Close()
		if e != nil {
			return Result{}, activation.QualificationReport{}, activation.Report{}, e
		}
		if ce != nil {
			return Result{}, activation.QualificationReport{}, activation.Report{}, ce
		}
		if len(b) > maxEvidenceMemberBytes {
			return Result{}, activation.QualificationReport{}, activation.Report{}, fmt.Errorf("oversized RC4 evidence member after read: %s", name)
		}
		content[name] = b
	}
	required := []string{"ARTIFACT-MANIFEST.json", "accepted-rc3-target-preflight.json", "accepted-rc3-windows-acceptance.json", "install-plan.json", "isolated-activation-qualification.json", "isolated-activation-qualification.md", "loot-bridge-lock.json"}
	for _, req := range required {
		if _, ok := content[req]; !ok {
			return Result{}, activation.QualificationReport{}, activation.Report{}, fmt.Errorf("missing RC4 evidence member: %s", req)
		}
	}
	var mf artifactManifest
	if err := json.Unmarshal(content["ARTIFACT-MANIFEST.json"], &mf); err != nil {
		return Result{}, activation.QualificationReport{}, activation.Report{}, err
	}
	if mf.SchemaVersion != "modops.artifact-manifest.v4.2.0" || mf.Product != "Skyrim ModOps TW v4.5.0 RC4 Isolated Activation Qualification Transaction" || mf.Version != lock.AcceptedCandidate || mf.Kind != "V450_RC4_ISOLATED_ACTIVATION_QUALIFICATION" {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 artifact manifest identity mismatch")
	}
	if len(content) != 7 || len(mf.Files) != 6 {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 artifact physical/manifest entry count mismatch")
	}
	for _, e := range mf.Files {
		b, ok := content[e.Path]
		if !ok {
			return Result{}, activation.QualificationReport{}, activation.Report{}, fmt.Errorf("manifest payload missing: %s", e.Path)
		}
		if int64(len(b)) != e.Size || !strings.EqualFold(hashx.Bytes(b), e.SHA256) {
			return Result{}, activation.QualificationReport{}, activation.Report{}, fmt.Errorf("manifest payload identity mismatch: %s", e.Path)
		}
	}
	rb, ok := content[lock.Expected.ReportMember]
	if !ok {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 report member missing")
	}
	if !strings.EqualFold(hashx.Bytes(rb), lock.Expected.ReportSHA256) {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 accepted report SHA-256 mismatch")
	}
	var report activation.QualificationReport
	if err := json.Unmarshal(rb, &report); err != nil {
		return Result{}, activation.QualificationReport{}, activation.Report{}, err
	}
	var accepted activation.Report
	if err := json.Unmarshal(content["accepted-rc3-target-preflight.json"], &accepted); err != nil {
		return Result{}, activation.QualificationReport{}, activation.Report{}, err
	}

	if report.Version != lock.AcceptedCandidate || report.Passed != lock.Expected.Passed || !report.Passed || report.TransactionResult != lock.Expected.TransactionResult || report.TransactionID != lock.Expected.TransactionID || !strings.EqualFold(report.AcceptedRC3EvidenceSHA256, lock.Expected.AcceptedRC3EvidenceSHA256) {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 accepted report identity/result mismatch")
	}
	if len(report.AllowedMO2Writes) != lock.Expected.AllowedWriteCount || len(report.ObservedMO2Writes) != lock.Expected.ObservedWriteCount || !report.ExactMO2WriteSetMatch || !sameStringSetFold(report.AllowedMO2Writes, report.ObservedMO2Writes) {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 exact MO2 write set mismatch")
	}
	ds := report.DisposableModlistStats
	if ds.EntryCount != lock.Expected.DisposableModlistEntries || ds.EnabledCount != lock.Expected.DisposableModlistEnabled || ds.DisabledCount != lock.Expected.DisposableModlistDisabled || ds.ForeignCount != lock.Expected.DisposableModlistForeign || len(ds.ParseProblems) != 0 || len(ds.DuplicateNames) != 0 || report.DisposableModlistEntryCount != 1 || !report.DisposableModlistEnabled {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 disposable modlist semantics mismatch")
	}
	if !report.QualificationValidationPassed || !report.QualificationModRemoved || !report.QualificationProfileRemoved || !report.RecoveryJournalRemoved || !report.FormalProfileUnchanged || !report.OverwriteUnchanged || !report.ModsInventoryUnchanged || !report.SourceArchiveIdentityStable {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 rollback/protected-target safety mismatch")
	}
	if !report.RealMO2WriteAttempted || report.RealMO2WriteScope != "DISPOSABLE_QUALIFICATION_MOD_AND_PROFILE_ONLY" || report.FormalProfileWriteAttempted || !report.ModActivationAttempted || report.ModActivationScope != "DISPOSABLE_PROFILE_ONLY" || report.ProductionModActivationAuthorized || report.LootCandidateSortExecuted || report.LoadOrderApplied || report.CloudCallsMade {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 accepted capability boundary mismatch")
	}
	if accepted.BeforeTarget.FormalProfileSnapshot.Digest != lock.Expected.FormalProfileSHA256 || accepted.BeforeTarget.OverwriteSnapshot.Digest != lock.Expected.OverwriteSHA256 || accepted.BeforeTarget.ModsTopLevelInventory.Digest != lock.Expected.ModsInventorySHA256 || !accepted.ProtectedTargetsUnchanged {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 parent protected-target digest mismatch")
	}
	if !accepted.LootBridge.Passed || !strings.EqualFold(accepted.LootBridge.LootCLI.SHA256, lock.Expected.LootCLISHA256) || !strings.EqualFold(accepted.LootBridge.Libloot.SHA256, lock.Expected.LiblootSHA256) || !strings.EqualFold(accepted.LootBridge.Qt6Core.SHA256, lock.Expected.Qt6CoreSHA256) || !accepted.LootBridge.PluginListOutputPathString || accepted.LootBridge.CandidateSortExecuted || accepted.LootBridge.LoadOrderApplied {
		return Result{}, activation.QualificationReport{}, activation.Report{}, errors.New("RC4 parent LOOT bridge lock mismatch")
	}
	out := Result{Passed: true, Classification: lock.Classification, AcceptedCandidate: lock.AcceptedCandidate, EvidenceSHA256: strings.ToUpper(h.SHA256), EvidenceSizeBytes: info.Size(), ManifestFilesVerified: len(mf.Files), TransactionID: report.TransactionID, AllowedWriteCount: len(report.AllowedMO2Writes), ObservedWriteCount: len(report.ObservedMO2Writes), DisposableModlistEntries: ds.EntryCount, DisposableModlistForeign: ds.ForeignCount, ExactWriteSet: true, RollbackComplete: true, ProtectedTargetsUnchanged: true, ProductionActivationAuthorized: false}
	return out, report, accepted, nil
}

func sameStringSetFold(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	m := map[string]int{}
	for _, x := range a {
		m[strings.ToLower(filepath.Clean(x))]++
	}
	for _, x := range b {
		k := strings.ToLower(filepath.Clean(x))
		m[k]--
		if m[k] < 0 {
			return false
		}
	}
	for _, v := range m {
		if v != 0 {
			return false
		}
	}
	return true
}
