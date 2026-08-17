package modarchive

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
)

type TargetPreflightInput struct {
	Version       string
	GameRoot      string
	MO2Root       string
	ProfileName   string
	ProfileRoot   string
	ModsRoot      string
	OverwriteRoot string
	Archive       Prepared
}

type TargetFileIdentity struct {
	Path      string `json:"path"`
	SizeBytes int64  `json:"size_bytes"`
	SHA256    string `json:"sha256"`
}

type TopLevelEntry struct {
	Name      string `json:"name"`
	Kind      string `json:"kind"`
	SizeBytes int64  `json:"size_bytes,omitempty"`
}

type TopLevelInventory struct {
	Entries []TopLevelEntry `json:"entries"`
	Digest  string          `json:"digest"`
}

type ProcessInventory struct {
	Evaluated     bool     `json:"evaluated"`
	ActiveBlocked []string `json:"active_blocked"`
	BlockedNames  []string `json:"blocked_names"`
}

type TargetPreflightReport struct {
	SchemaVersion                string             `json:"schema_version"`
	Version                      string             `json:"version"`
	GeneratedAt                  time.Time          `json:"generated_at"`
	Passed                       bool               `json:"passed"`
	GameRoot                     string             `json:"game_root"`
	MO2Root                      string             `json:"mo2_root"`
	ProfileName                  string             `json:"profile_name"`
	ProfileRoot                  string             `json:"profile_root"`
	ModsRoot                     string             `json:"mods_root"`
	OverwriteRoot                string             `json:"overwrite_root"`
	ModOrganizerExe              TargetFileIdentity `json:"modorganizer_exe"`
	ModOrganizerIni              TargetFileIdentity `json:"modorganizer_ini"`
	FormalProfileSnapshot        TreeSnapshot       `json:"formal_profile_snapshot"`
	OverwriteSnapshot            TreeSnapshot       `json:"overwrite_snapshot"`
	ModsTopLevelInventory        TopLevelInventory  `json:"mods_top_level_inventory"`
	Archive                      Identity           `json:"archive_identity"`
	InstallPlan                  Plan               `json:"install_plan"`
	PreviewTransactionID         string             `json:"preview_transaction_id"`
	PlannedCanaryMod             string             `json:"planned_canary_mod"`
	PlannedCanaryProfile         string             `json:"planned_canary_profile"`
	PlannedCanaryModAbsent       bool               `json:"planned_canary_mod_absent"`
	PlannedCanaryProfileAbsent   bool               `json:"planned_canary_profile_absent"`
	ProcessInventory             ProcessInventory   `json:"process_inventory"`
	RealMO2WriteAttempted        bool               `json:"real_mo2_write_attempted"`
	PermanentModInstallAttempted bool               `json:"permanent_mod_install_attempted"`
	FormalProfileWriteAttempted  bool               `json:"formal_profile_write_attempted"`
	CloudCallsMade               bool               `json:"cloud_calls_made"`
	WriteTransactionAvailable    bool               `json:"write_transaction_available"`
	Problems                     []string           `json:"problems,omitempty"`
}

func RunTargetPreflight(in TargetPreflightInput) (TargetPreflightReport, error) {
	r := TargetPreflightReport{
		SchemaVersion: "modops.v440-real-mo2-target-preflight.v1", Version: in.Version, GeneratedAt: time.Now().UTC(),
		GameRoot: in.GameRoot, MO2Root: in.MO2Root, ProfileName: in.ProfileName, ProfileRoot: in.ProfileRoot, ModsRoot: in.ModsRoot, OverwriteRoot: in.OverwriteRoot,
		Archive: in.Archive.IdentityBefore, InstallPlan: in.Archive.Plan,
		RealMO2WriteAttempted: false, PermanentModInstallAttempted: false, FormalProfileWriteAttempted: false, CloudCallsMade: false, WriteTransactionAvailable: false,
	}
	if strings.TrimSpace(in.MO2Root) == "" || strings.TrimSpace(in.ProfileRoot) == "" || strings.TrimSpace(in.ProfileName) == "" {
		return r, errors.New("MO2/profile identity incomplete")
	}
	mo2, _, err := filex.RequireDirectory(in.MO2Root)
	if err != nil {
		return r, fmt.Errorf("MO2 root: %w", err)
	}
	prof, _, err := filex.RequireDirectory(in.ProfileRoot)
	if err != nil {
		return r, fmt.Errorf("profile root: %w", err)
	}
	mods, _, err := filex.RequireDirectory(in.ModsRoot)
	if err != nil {
		return r, fmt.Errorf("mods root: %w", err)
	}
	ow, _, err := filex.RequireDirectory(in.OverwriteRoot)
	if err != nil {
		return r, fmt.Errorf("overwrite root: %w", err)
	}
	r.MO2Root, r.ProfileRoot, r.ModsRoot, r.OverwriteRoot = mo2, prof, mods, ow
	profilesRoot := filepath.Join(mo2, "profiles")
	if !pathWithin(profilesRoot, prof) {
		return r, errors.New("selected profile is not contained by canonical MO2 profiles root")
	}
	if !samePath(filepath.Join(mo2, "mods"), mods) {
		return r, errors.New("mods root is not canonical MO2\\mods")
	}
	if !samePath(filepath.Join(mo2, "overwrite"), ow) {
		return r, errors.New("overwrite root is not canonical MO2\\overwrite")
	}
	if filepath.Base(prof) != in.ProfileName {
		return r, errors.New("profile directory name does not equal normalized selected profile")
	}
	r.ModOrganizerExe, err = captureTargetFile(filepath.Join(mo2, "ModOrganizer.exe"))
	if err != nil {
		return r, fmt.Errorf("ModOrganizer.exe: %w", err)
	}
	r.ModOrganizerIni, err = captureTargetFile(filepath.Join(mo2, "ModOrganizer.ini"))
	if err != nil {
		return r, fmt.Errorf("ModOrganizer.ini: %w", err)
	}
	for _, required := range []string{"modlist.txt", "plugins.txt", "loadorder.txt"} {
		if _, _, err := filex.RequireRegular(filepath.Join(prof, required)); err != nil {
			return r, fmt.Errorf("selected profile missing/unsafe %s: %w", required, err)
		}
	}
	r.FormalProfileSnapshot, err = SnapshotTree(prof)
	if err != nil {
		return r, fmt.Errorf("formal profile snapshot: %w", err)
	}
	r.OverwriteSnapshot, err = SnapshotTree(ow)
	if err != nil {
		return r, fmt.Errorf("overwrite snapshot: %w", err)
	}
	r.ModsTopLevelInventory, err = snapshotTopLevel(mods)
	if err != nil {
		return r, fmt.Errorf("mods top-level inventory: %w", err)
	}
	r.PreviewTransactionID = strings.ToLower(hashx.String(strings.ToUpper(in.Archive.IdentityBefore.SHA256) + "|" + strings.ToLower(mo2) + "|" + strings.ToLower(prof) + "|v440rc2")[:12])
	r.PlannedCanaryMod = filepath.Join(mods, "_ModOpsCanary-"+r.PreviewTransactionID)
	r.PlannedCanaryProfile = filepath.Join(profilesRoot, "_ModOpsCanary-"+r.PreviewTransactionID)
	r.PlannedCanaryModAbsent = pathAbsent(r.PlannedCanaryMod)
	r.PlannedCanaryProfileAbsent = pathAbsent(r.PlannedCanaryProfile)
	if !r.PlannedCanaryModAbsent || !r.PlannedCanaryProfileAbsent {
		return r, errors.New("planned canary path already exists")
	}
	r.ProcessInventory = collectBlockedProcesses()
	if !r.ProcessInventory.Evaluated {
		return r, errors.New("Windows process inventory was not evaluated")
	}
	if len(r.ProcessInventory.ActiveBlocked) > 0 {
		return r, fmt.Errorf("blocked MO2/Skyrim/tool process is active: %s", strings.Join(r.ProcessInventory.ActiveBlocked, ", "))
	}
	current, err := CaptureIdentity(in.Archive.IdentityBefore.Path)
	if err != nil {
		return r, err
	}
	if !sameIdentity(in.Archive.IdentityBefore, current) {
		return r, errors.New("archive identity drifted during target preflight")
	}
	r.Passed = true
	return r, nil
}

func captureTargetFile(path string) (TargetFileIdentity, error) {
	abs, info, err := filex.RequireRegular(path)
	if err != nil {
		return TargetFileIdentity{}, err
	}
	h, err := hashx.FileStable(abs, 3)
	if err != nil {
		return TargetFileIdentity{}, err
	}
	return TargetFileIdentity{Path: abs, SizeBytes: info.Size(), SHA256: strings.ToUpper(h.SHA256)}, nil
}
func pathAbsent(path string) bool { _, err := os.Lstat(path); return os.IsNotExist(err) }
func samePath(a, b string) bool {
	aa, _ := filepath.Abs(a)
	bb, _ := filepath.Abs(b)
	return strings.EqualFold(filepath.Clean(aa), filepath.Clean(bb))
}
func pathWithin(root, path string) bool {
	rr, _ := filepath.Abs(root)
	pp, _ := filepath.Abs(path)
	rel, err := filepath.Rel(rr, pp)
	if err != nil {
		return false
	}
	return rel != ".." && !strings.HasPrefix(rel, ".."+string(os.PathSeparator))
}
func snapshotTopLevel(root string) (TopLevelInventory, error) {
	entries, err := os.ReadDir(root)
	if err != nil {
		return TopLevelInventory{}, err
	}
	out := TopLevelInventory{}
	var lines []string
	for _, e := range entries {
		name := e.Name()
		abs := filepath.Join(root, name)
		if err := filex.EnsureNoSymlinkComponents(abs); err != nil {
			return out, err
		}
		info, err := os.Lstat(abs)
		if err != nil {
			return out, err
		}
		kind := "OTHER"
		var size int64
		if info.IsDir() {
			kind = "DIRECTORY"
		} else if info.Mode().IsRegular() {
			kind = "FILE"
			size = info.Size()
		} else {
			return out, fmt.Errorf("unsupported top-level filesystem node: %s", abs)
		}
		out.Entries = append(out.Entries, TopLevelEntry{Name: name, Kind: kind, SizeBytes: size})
		lines = append(lines, strings.ToLower(name)+"\x00"+kind+fmt.Sprintf("\x00%d", size))
	}
	sort.Slice(out.Entries, func(i, j int) bool {
		return strings.ToLower(out.Entries[i].Name) < strings.ToLower(out.Entries[j].Name)
	})
	sort.Strings(lines)
	out.Digest = strings.ToUpper(hashx.String(strings.Join(lines, "\n") + "\n"))
	return out, nil
}

func (r TargetPreflightReport) Markdown() string {
	b := strings.Builder{}
	fmt.Fprintf(&b, "# v4.4.0 RC2 Real MO2 Target Preflight\n\n")
	fmt.Fprintf(&b, "- Passed: `%t`\n- MO2: `%s`\n- Profile: `%s`\n- Mods: `%s`\n- Overwrite: `%s`\n", r.Passed, r.MO2Root, r.ProfileRoot, r.ModsRoot, r.OverwriteRoot)
	fmt.Fprintf(&b, "- Formal Profile digest: `%s`\n- Overwrite digest: `%s`\n- Mods top-level digest: `%s`\n", r.FormalProfileSnapshot.Digest, r.OverwriteSnapshot.Digest, r.ModsTopLevelInventory.Digest)
	fmt.Fprintf(&b, "- Planned Canary MOD: `%s` (absent=%t)\n- Planned Canary Profile: `%s` (absent=%t)\n", r.PlannedCanaryMod, r.PlannedCanaryModAbsent, r.PlannedCanaryProfile, r.PlannedCanaryProfileAbsent)
	fmt.Fprintf(&b, "- Process inventory evaluated: `%t`\n- Active blocked processes: `%v`\n", r.ProcessInventory.Evaluated, r.ProcessInventory.ActiveBlocked)
	fmt.Fprintf(&b, "- REAL_MO2_WRITE_ATTEMPTED=false\n- WRITE_TRANSACTION_AVAILABLE=false\n")
	return b.String()
}

func (r TargetPreflightReport) JSONBytes() ([]byte, error) { return json.MarshalIndent(r, "", "  ") }
