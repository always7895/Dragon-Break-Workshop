package modarchive

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
)

type FailurePoint string

const (
	FailNone              FailurePoint = "NONE"
	FailAfterModDir       FailurePoint = "AFTER_MOD_DIRECTORY_CREATION"
	FailAfterFirstFile    FailurePoint = "AFTER_FIRST_FILE"
	FailExtractionHalfway FailurePoint = "EXTRACTION_HALFWAY"
	FailAfterExtraction   FailurePoint = "AFTER_COMPLETE_EXTRACTION"
	FailAfterModlist      FailurePoint = "AFTER_CANARY_MODLIST_WRITE"
	FailValidation        FailurePoint = "VALIDATION_FAILURE"
	FailProcessInterrupt  FailurePoint = "SIMULATED_PROCESS_INTERRUPTION"
	FailRollbackInterrupt FailurePoint = "ROLLBACK_INTERRUPTION"
)

type TreeFile struct {
	Path   string `json:"path"`
	Size   int64  `json:"size"`
	SHA256 string `json:"sha256"`
}

type TreeSnapshot struct {
	Files  []TreeFile `json:"files"`
	Digest string     `json:"digest"`
}

type TransactionReport struct {
	SchemaVersion                string   `json:"schema_version"`
	Scenario                     string   `json:"scenario"`
	TransactionID                string   `json:"transaction_id"`
	ExpectedSuccess              bool     `json:"expected_success"`
	TransactionResult            string   `json:"transaction_result"`
	InjectedFailure              bool     `json:"injected_failure"`
	RollbackSucceeded            bool     `json:"rollback_succeeded"`
	RecoveryUsed                 bool     `json:"recovery_used"`
	SourceIdentityStable         bool     `json:"source_identity_stable"`
	ExactWriteSetMatch           bool     `json:"exact_write_set_match"`
	CanaryModRemoved             bool     `json:"canary_mod_removed"`
	CanaryProfileRemoved         bool     `json:"canary_profile_removed"`
	FormalProfileUnchanged       bool     `json:"formal_profile_unchanged"`
	ExistingModsUnchanged        bool     `json:"existing_mods_unchanged"`
	OverwriteUnchanged           bool     `json:"overwrite_unchanged"`
	RealMO2WriteAttempted        bool     `json:"real_mo2_write_attempted"`
	PermanentModInstallAttempted bool     `json:"permanent_mod_install_attempted"`
	AllowedWrites                []string `json:"allowed_writes"`
	ObservedWrites               []string `json:"observed_writes"`
	Problems                     []string `json:"problems,omitempty"`
}

type Sandbox struct {
	Root          string
	FormalProfile string
	ModsRoot      string
	Overwrite     string
}

type recorder struct {
	root     string
	allowed  map[string]bool
	observed map[string]bool
}

func newRecorder(root string, allowed []string) *recorder {
	m := map[string]bool{}
	for _, p := range allowed {
		m[filepath.ToSlash(p)] = true
	}
	return &recorder{root: root, allowed: m, observed: map[string]bool{}}
}

func (r *recorder) mark(abs string) error {
	rel, err := filepath.Rel(r.root, abs)
	if err != nil {
		return err
	}
	rel = filepath.ToSlash(rel)
	r.observed[rel] = true
	if !r.allowed[rel] {
		return fmt.Errorf("unexpected write path: %s", rel)
	}
	return nil
}

func (r *recorder) mkdir(abs string) error {
	if err := r.mark(abs); err != nil {
		return err
	}
	return os.Mkdir(abs, 0o700)
}

func (r *recorder) mkdirAll(abs string) error {
	rootAbs, _ := filepath.Abs(r.root)
	abs2, _ := filepath.Abs(abs)
	rel, err := filepath.Rel(rootAbs, abs2)
	if err != nil {
		return err
	}
	cur := rootAbs
	for _, part := range strings.Split(filepath.Clean(rel), string(os.PathSeparator)) {
		if part == "." || part == "" {
			continue
		}
		cur = filepath.Join(cur, part)
		if _, err := os.Lstat(cur); os.IsNotExist(err) {
			if err := r.mark(cur); err != nil {
				return err
			}
			if err := os.Mkdir(cur, 0o700); err != nil {
				return err
			}
		} else if err != nil {
			return err
		}
	}
	return nil
}

func (r *recorder) create(abs string, data []byte) error {
	if err := r.mkdirAll(filepath.Dir(abs)); err != nil {
		return err
	}
	if err := r.mark(abs); err != nil {
		return err
	}
	f, err := os.OpenFile(abs, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	if _, err = f.Write(data); err != nil {
		f.Close()
		return err
	}
	if err = f.Sync(); err != nil {
		f.Close()
		return err
	}
	return f.Close()
}

func (r *recorder) overwrite(abs string, data []byte) error {
	if err := r.mark(abs); err != nil {
		return err
	}
	f, err := os.OpenFile(abs, os.O_WRONLY|os.O_TRUNC, 0o600)
	if err != nil {
		return err
	}
	if _, err = f.Write(data); err != nil {
		f.Close()
		return err
	}
	if err = f.Sync(); err != nil {
		f.Close()
		return err
	}
	return f.Close()
}

func (r *recorder) withinAllowed() bool {
	for k := range r.observed {
		if !r.allowed[k] {
			return false
		}
	}
	return true
}

func (r *recorder) complete() bool {
	if !r.withinAllowed() || len(r.observed) != len(r.allowed) {
		return false
	}
	for k := range r.allowed {
		if !r.observed[k] {
			return false
		}
	}
	return true
}

func sortedKeys(m map[string]bool) []string {
	out := make([]string, 0, len(m))
	for k := range m {
		out = append(out, k)
	}
	sort.Strings(out)
	return out
}

func CreateSyntheticFormalEnvironment(root string) (Sandbox, error) {
	s := Sandbox{
		Root:          root,
		FormalProfile: filepath.Join(root, "formal", "profiles", "Formal"),
		ModsRoot:      filepath.Join(root, "formal", "mods"),
		Overwrite:     filepath.Join(root, "formal", "overwrite"),
	}
	for _, d := range []string{s.FormalProfile, s.ModsRoot, s.Overwrite, filepath.Join(s.ModsRoot, "ExistingMod")} {
		if err := os.MkdirAll(d, 0o700); err != nil {
			return s, err
		}
	}
	files := map[string]string{
		filepath.Join(s.FormalProfile, "modlist.txt"):        "+ExistingMod\r\n",
		filepath.Join(s.FormalProfile, "plugins.txt"):        "# synthetic formal profile\r\n",
		filepath.Join(s.FormalProfile, "loadorder.txt"):      "# synthetic formal profile\r\n",
		filepath.Join(s.ModsRoot, "ExistingMod", "keep.txt"): "existing-mod-byte-lock\r\n",
		filepath.Join(s.Overwrite, "keep.txt"):               "overwrite-byte-lock\r\n",
	}
	for p, v := range files {
		if err := os.WriteFile(p, []byte(v), 0o600); err != nil {
			return s, err
		}
	}
	return s, nil
}

func SnapshotTree(root string) (TreeSnapshot, error) {
	files, err := filex.WalkRegularFiles(root)
	if err != nil {
		return TreeSnapshot{}, err
	}
	s := TreeSnapshot{}
	var b strings.Builder
	for _, rel := range files {
		abs := filepath.Join(root, filepath.FromSlash(rel))
		st, err := hashx.FileStable(abs, 3)
		if err != nil {
			return TreeSnapshot{}, err
		}
		h := strings.ToUpper(st.SHA256)
		s.Files = append(s.Files, TreeFile{Path: rel, Size: st.Size, SHA256: h})
		fmt.Fprintf(&b, "%s\x00%d\x00%s\n", rel, st.Size, h)
	}
	s.Digest = strings.ToUpper(hashx.String(b.String()))
	return s, nil
}

func buildAllowed(s Sandbox, txid string, p Plan) ([]string, string, string, string, error) {
	canaryMod := filepath.Join(s.ModsRoot, "_ModOpsCanary-"+txid)
	canaryProfile := filepath.Join(s.Root, "formal", "profiles", "_ModOpsCanary-"+txid)
	journal := filepath.Join(s.Root, ".modops", "transactions", txid+".json")
	set := map[string]bool{}
	addAbs := func(abs string) {
		rel, _ := filepath.Rel(s.Root, abs)
		set[filepath.ToSlash(rel)] = true
	}
	addAbs(canaryMod)
	addAbs(filepath.Join(canaryMod, ".modops-owner.json"))
	for _, e := range p.Entries {
		t := filepath.Join(canaryMod, filepath.FromSlash(e.TargetPath))
		addAbs(t)
		cur := filepath.Dir(t)
		for cur != canaryMod && strings.HasPrefix(cur, canaryMod) {
			addAbs(cur)
			cur = filepath.Dir(cur)
		}
	}
	addAbs(canaryProfile)
	addAbs(filepath.Join(canaryProfile, ".modops-owner.json"))
	formalFiles, err := filex.WalkRegularFiles(s.FormalProfile)
	if err != nil {
		return nil, "", "", "", err
	}
	for _, rel := range formalFiles {
		addAbs(filepath.Join(canaryProfile, filepath.FromSlash(rel)))
	}
	addAbs(filepath.Join(s.Root, ".modops"))
	addAbs(filepath.Join(s.Root, ".modops", "transactions"))
	addAbs(journal)
	return sortedKeys(set), canaryMod, canaryProfile, journal, nil
}

func RunTransaction(prep Prepared, s Sandbox, fp FailurePoint) (TransactionReport, error) {
	txid := strings.ToLower(hashx.String(prep.IdentityBefore.SHA256 + "|" + string(fp) + "|v440rc1")[:12])
	allowed, canaryMod, canaryProfile, journal, err := buildAllowed(s, txid, prep.Plan)
	if err != nil {
		return TransactionReport{}, err
	}
	rec := newRecorder(s.Root, allowed)
	report := TransactionReport{
		SchemaVersion: "modops.v440-canary-transaction-report.v1", Scenario: string(fp), TransactionID: txid,
		ExpectedSuccess: fp == FailNone, AllowedWrites: allowed, RealMO2WriteAttempted: false,
		PermanentModInstallAttempted: false,
	}
	beforeProfile, err := SnapshotTree(s.FormalProfile)
	if err != nil {
		return report, err
	}
	beforeMods, err := SnapshotTree(filepath.Join(s.ModsRoot, "ExistingMod"))
	if err != nil {
		return report, err
	}
	beforeOverwrite, err := SnapshotTree(s.Overwrite)
	if err != nil {
		return report, err
	}

	owner := func(kind string) []byte {
		b, _ := json.Marshal(map[string]any{"schema_version": "modops.owner.v1", "transaction_id": txid, "artifact_kind": kind})
		return append(b, '\n')
	}
	journalData, _ := json.MarshalIndent(map[string]any{
		"schema_version": "modops.v440-transaction-journal.v1", "transaction_id": txid,
		"canary_mod": canaryMod, "canary_profile": canaryProfile,
	}, "", "  ")
	journalData = append(journalData, '\n')
	injected := func(point FailurePoint) error {
		if fp == point {
			report.InjectedFailure = true
			return fmt.Errorf("injected failure: %s", point)
		}
		return nil
	}

	runErr := func() error {
		if err := rec.create(journal, journalData); err != nil {
			return err
		}
		if err := rec.mkdir(canaryMod); err != nil {
			return err
		}
		if err := rec.create(filepath.Join(canaryMod, ".modops-owner.json"), owner("CANARY_MOD")); err != nil {
			return err
		}
		if err := injected(FailAfterModDir); err != nil {
			return err
		}
		halfway := (len(prep.Plan.Entries) + 1) / 2
		for i, e := range prep.Plan.Entries {
			src := filepath.Join(prep.StagingRoot, filepath.FromSlash(e.ArchivePath))
			dst := filepath.Join(canaryMod, filepath.FromSlash(e.TargetPath))
			data, err := readBounded(src, e.SizeBytes)
			if err != nil {
				return err
			}
			if err := rec.create(dst, data); err != nil {
				return err
			}
			if i == 0 {
				if err := injected(FailAfterFirstFile); err != nil {
					return err
				}
			}
			if i+1 == halfway {
				if err := injected(FailExtractionHalfway); err != nil {
					return err
				}
			}
		}
		if err := injected(FailAfterExtraction); err != nil {
			return err
		}
		if err := rec.mkdir(canaryProfile); err != nil {
			return err
		}
		if err := rec.create(filepath.Join(canaryProfile, ".modops-owner.json"), owner("CANARY_PROFILE")); err != nil {
			return err
		}
		formalFiles, err := filex.WalkRegularFiles(s.FormalProfile)
		if err != nil {
			return err
		}
		for _, rel := range formalFiles {
			data, err := os.ReadFile(filepath.Join(s.FormalProfile, filepath.FromSlash(rel)))
			if err != nil {
				return err
			}
			if err := rec.create(filepath.Join(canaryProfile, filepath.FromSlash(rel)), data); err != nil {
				return err
			}
		}
		modlist := filepath.Join(canaryProfile, "modlist.txt")
		data, err := os.ReadFile(modlist)
		if err != nil {
			return err
		}
		data = append([]byte("+_ModOpsCanary-"+txid+"\r\n"), data...)
		if err := rec.overwrite(modlist, data); err != nil {
			return err
		}
		if err := injected(FailAfterModlist); err != nil {
			return err
		}
		if fp == FailValidation {
			report.InjectedFailure = true
			return errors.New("injected validation failure")
		}
		if err := validateCanary(prep, canaryMod, canaryProfile, txid); err != nil {
			return err
		}
		if fp == FailProcessInterrupt {
			report.InjectedFailure = true
			report.RecoveryUsed = true
			return errors.New("simulated process interruption")
		}
		return nil
	}()

	report.ObservedWrites = sortedKeys(rec.observed)
	report.ExactWriteSetMatch = rec.withinAllowed()

	switch fp {
	case FailProcessInterrupt:
		if err := recoverOwned(s, txid, canaryMod, canaryProfile, journal); err != nil {
			report.Problems = append(report.Problems, "recovery: "+err.Error())
		} else {
			report.RollbackSucceeded = true
		}
	case FailRollbackInterrupt:
		report.InjectedFailure = true
		if err := rollbackOwned(s, txid, canaryMod, canaryProfile, journal, true); err == nil {
			report.Problems = append(report.Problems, "rollback interruption was not injected")
		} else {
			report.RecoveryUsed = true
			if recErr := recoverOwned(s, txid, canaryMod, canaryProfile, journal); recErr != nil {
				report.Problems = append(report.Problems, "recovery: "+recErr.Error())
			} else {
				report.RollbackSucceeded = true
			}
		}
	default:
		if err := rollbackOwned(s, txid, canaryMod, canaryProfile, journal, false); err != nil {
			report.Problems = append(report.Problems, "rollback: "+err.Error())
		} else {
			report.RollbackSucceeded = true
		}
	}

	if runErr != nil && fp == FailNone {
		report.Problems = append(report.Problems, "transaction: "+runErr.Error())
	}
	if runErr == nil && fp != FailNone && fp != FailRollbackInterrupt {
		report.Problems = append(report.Problems, "expected failure was not injected")
	}

	_, modErr := os.Lstat(canaryMod)
	report.CanaryModRemoved = os.IsNotExist(modErr)
	_, profErr := os.Lstat(canaryProfile)
	report.CanaryProfileRemoved = os.IsNotExist(profErr)
	afterProfile, _ := SnapshotTree(s.FormalProfile)
	afterMods, _ := SnapshotTree(filepath.Join(s.ModsRoot, "ExistingMod"))
	afterOverwrite, _ := SnapshotTree(s.Overwrite)
	report.FormalProfileUnchanged = beforeProfile.Digest == afterProfile.Digest
	report.ExistingModsUnchanged = beforeMods.Digest == afterMods.Digest
	report.OverwriteUnchanged = beforeOverwrite.Digest == afterOverwrite.Digest
	current, err := CaptureIdentity(prep.IdentityBefore.Path)
	report.SourceIdentityStable = err == nil && sameIdentity(prep.IdentityBefore, current)

	contract := report.RollbackSucceeded && report.CanaryModRemoved && report.CanaryProfileRemoved &&
		report.FormalProfileUnchanged && report.ExistingModsUnchanged && report.OverwriteUnchanged &&
		report.ExactWriteSetMatch && report.SourceIdentityStable
	successContract := contract && rec.complete()
	if fp == FailNone && runErr == nil && successContract {
		report.TransactionResult = "PASS_ROLLED_BACK"
	} else if fp != FailNone && (runErr != nil || fp == FailRollbackInterrupt) && contract {
		report.TransactionResult = "EXPECTED_FAILURE_ROLLED_BACK"
	} else {
		report.TransactionResult = "FAIL_CONTRACT"
	}
	if report.TransactionResult == "FAIL_CONTRACT" {
		return report, errors.New("canary transaction contract failed")
	}
	return report, nil
}

func readBounded(path string, expected int64) ([]byte, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	b, err := io.ReadAll(io.LimitReader(f, expected+1))
	if err != nil {
		return nil, err
	}
	if int64(len(b)) != expected {
		return nil, fmt.Errorf("staging size mismatch: %s", path)
	}
	return b, nil
}

func validateCanary(prep Prepared, mod, profile, txid string) error {
	for _, e := range prep.Plan.Entries {
		src := filepath.Join(prep.StagingRoot, filepath.FromSlash(e.ArchivePath))
		dst := filepath.Join(mod, filepath.FromSlash(e.TargetPath))
		hs, err := hashx.File(src)
		if err != nil {
			return err
		}
		hd, err := hashx.File(dst)
		if err != nil {
			return err
		}
		if hs != hd {
			return fmt.Errorf("canary content hash mismatch: %s", e.TargetPath)
		}
	}
	ml, err := os.ReadFile(filepath.Join(profile, "modlist.txt"))
	if err != nil {
		return err
	}
	if !strings.Contains(string(ml), "+_ModOpsCanary-"+txid) {
		return errors.New("canary modlist does not enable canary mod")
	}
	return nil
}

func rollbackOwned(s Sandbox, txid, mod, profile, journal string, inject bool) error {
	if err := removeOwned(profile, txid, "CANARY_PROFILE"); err != nil {
		return err
	}
	if inject {
		return errors.New("injected rollback interruption after canary profile removal")
	}
	if err := removeOwned(mod, txid, "CANARY_MOD"); err != nil {
		return err
	}
	if err := os.Remove(journal); err != nil && !os.IsNotExist(err) {
		return err
	}
	cleanupEmpty(filepath.Dir(journal), filepath.Join(s.Root, ".modops"))
	return nil
}

func recoverOwned(s Sandbox, txid, mod, profile, journal string) error {
	if err := removeOwned(profile, txid, "CANARY_PROFILE"); err != nil {
		return err
	}
	if err := removeOwned(mod, txid, "CANARY_MOD"); err != nil {
		return err
	}
	if err := os.Remove(journal); err != nil && !os.IsNotExist(err) {
		return err
	}
	cleanupEmpty(filepath.Dir(journal), filepath.Join(s.Root, ".modops"))
	return nil
}

func removeOwned(root, txid, kind string) error {
	if _, err := os.Lstat(root); os.IsNotExist(err) {
		return nil
	} else if err != nil {
		return err
	}
	if err := filex.EnsureNoSymlinkComponents(root); err != nil {
		return err
	}
	if _, err := filex.WalkRegularFiles(root); err != nil {
		return fmt.Errorf("refusing rollback of unsafe owned tree: %w", err)
	}
	data, err := os.ReadFile(filepath.Join(root, ".modops-owner.json"))
	if err != nil {
		return err
	}
	var o map[string]any
	if err := json.Unmarshal(data, &o); err != nil {
		return err
	}
	if o["transaction_id"] != txid || o["artifact_kind"] != kind {
		return fmt.Errorf("owner marker mismatch: %s", root)
	}
	return os.RemoveAll(root)
}

func cleanupEmpty(dir, stop string) {
	for {
		if dir == stop || !strings.HasPrefix(dir, stop) {
			break
		}
		if err := os.Remove(dir); err != nil {
			break
		}
		dir = filepath.Dir(dir)
	}
}

func RunFailureMatrix(prep Prepared, base string) ([]TransactionReport, error) {
	points := []FailurePoint{
		FailAfterModDir, FailAfterFirstFile, FailExtractionHalfway, FailAfterExtraction,
		FailAfterModlist, FailValidation, FailProcessInterrupt, FailRollbackInterrupt,
	}
	var reports []TransactionReport
	for i, p := range points {
		root := filepath.Join(base, fmt.Sprintf("case-%02d-%s", i+1, strings.ToLower(string(p))))
		s, err := CreateSyntheticFormalEnvironment(root)
		if err != nil {
			return reports, err
		}
		r, err := RunTransaction(prep, s, p)
		reports = append(reports, r)
		if err != nil {
			return reports, fmt.Errorf("scenario %s: %w", p, err)
		}
		_ = os.RemoveAll(root)
	}
	return reports, nil
}

func AllFailureMatrixPassed(reports []TransactionReport) bool {
	if len(reports) != 8 {
		return false
	}
	for _, r := range reports {
		if r.TransactionResult != "EXPECTED_FAILURE_ROLLED_BACK" {
			return false
		}
	}
	return true
}

func ReportMarkdown(title string, reports []TransactionReport) string {
	var b strings.Builder
	b.WriteString("# " + title + "\n\n")
	for _, r := range reports {
		fmt.Fprintf(&b, "- `%s`: `%s`, rollback=%v, exact_write_set=%v, formal_unchanged=%v, existing_mods_unchanged=%v, overwrite_unchanged=%v\n",
			r.Scenario, r.TransactionResult, r.RollbackSucceeded, r.ExactWriteSetMatch,
			r.FormalProfileUnchanged, r.ExistingModsUnchanged, r.OverwriteUnchanged)
	}
	return b.String()
}
