package activation

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/discovery"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modarchive"
)

type Policy struct {
	SchemaVersion                string `json:"schema_version"`
	Phase                        string `json:"phase"`
	QualificationModPrefix       string `json:"qualification_mod_prefix"`
	FormalProfileWriteAuthorized bool   `json:"formal_profile_write_authorized"`
	ModActivationAuthorized      bool   `json:"mod_activation_authorized"`
	LootApplyAuthorized          bool   `json:"loot_apply_setloadorder_authorized"`
	CandidateSortAuthorized      bool   `json:"candidate_sort_execution_authorized"`
	LootBridge                   struct {
		LootCLISHA256          string `json:"lootcli_sha256"`
		LiblootSHA256          string `json:"libloot_sha256"`
		Qt6CoreSHA256          string `json:"qt6core_sha256"`
		LootCLIVersion         string `json:"lootcli_version"`
		LiblootVersion         string `json:"libloot_version"`
		RequiredContractString string `json:"required_contract_string"`
	} `json:"loot_bridge"`
}

type FileIdentity struct {
	Path      string `json:"path"`
	SizeBytes int64  `json:"size_bytes"`
	SHA256    string `json:"sha256"`
}

type LootBridgeReport struct {
	Passed                     bool         `json:"passed"`
	LootCLI                    FileIdentity `json:"lootcli"`
	Libloot                    FileIdentity `json:"libloot"`
	Qt6Core                    FileIdentity `json:"qt6core"`
	ExpectedLootCLIVersion     string       `json:"expected_lootcli_version"`
	ExpectedLiblootVersion     string       `json:"expected_libloot_version"`
	PluginListOutputPathString bool         `json:"plugin_list_output_path_contract"`
	CandidateSortExecuted      bool         `json:"candidate_sort_executed"`
	LoadOrderApplied           bool         `json:"load_order_applied"`
}

type ListStats struct {
	Path           string   `json:"path"`
	SHA256         string   `json:"sha256"`
	EntryCount     int      `json:"entry_count"`
	EnabledCount   int      `json:"enabled_count,omitempty"`
	DisabledCount  int      `json:"disabled_count,omitempty"`
	ForeignCount   int      `json:"foreign_count,omitempty"`
	DuplicateNames []string `json:"duplicate_names,omitempty"`
	ParseProblems  []string `json:"parse_problems,omitempty"`
}

type Report struct {
	SchemaVersion                    string                           `json:"schema_version"`
	Version                          string                           `json:"version"`
	GeneratedAt                      time.Time                        `json:"generated_at"`
	Passed                           bool                             `json:"passed"`
	Phase                            string                           `json:"phase"`
	GameRoot                         string                           `json:"game_root"`
	MO2Root                          string                           `json:"mo2_root"`
	ProfileName                      string                           `json:"profile_name"`
	ProfileRoot                      string                           `json:"profile_root"`
	ModsRoot                         string                           `json:"mods_root"`
	OverwriteRoot                    string                           `json:"overwrite_root"`
	QualificationModName             string                           `json:"qualification_mod_name"`
	QualificationModPath             string                           `json:"qualification_mod_path"`
	QualificationModAbsent           bool                             `json:"qualification_mod_absent"`
	ProspectiveModlistEntry          string                           `json:"prospective_modlist_entry"`
	ProspectiveModlistEntryAbsent    bool                             `json:"prospective_modlist_entry_absent"`
	ProspectiveFormalWriteSet        []string                         `json:"prospective_formal_write_set"`
	ProspectiveFormalWriteSetCount   int                              `json:"prospective_formal_write_set_count"`
	Modlist                          ListStats                        `json:"modlist"`
	Plugins                          ListStats                        `json:"plugins"`
	LoadOrder                        ListStats                        `json:"loadorder"`
	LootBridge                       LootBridgeReport                 `json:"loot_bridge"`
	BeforeTarget                     modarchive.TargetPreflightReport `json:"before_target"`
	AfterTarget                      modarchive.TargetPreflightReport `json:"after_target"`
	ProtectedTargetsUnchanged        bool                             `json:"protected_targets_unchanged"`
	FormalProfileWriteAuthorized     bool                             `json:"formal_profile_write_authorized"`
	ModActivationAuthorized          bool                             `json:"mod_activation_authorized"`
	LootApplySetLoadOrderAuthorized  bool                             `json:"loot_apply_setloadorder_authorized"`
	CandidateSortExecutionAuthorized bool                             `json:"candidate_sort_execution_authorized"`
	RealMO2WriteAttempted            bool                             `json:"real_mo2_write_attempted"`
	FormalProfileWriteAttempted      bool                             `json:"formal_profile_write_attempted"`
	ModActivationAttempted           bool                             `json:"mod_activation_attempted"`
	CloudCallsMade                   bool                             `json:"cloud_calls_made"`
	Problems                         []string                         `json:"problems,omitempty"`
}

type ModlistFormatLock struct {
	SchemaVersion  string `json:"schema_version"`
	Repository     string `json:"repository"`
	CommitSHA      string `json:"commit_sha"`
	SourcePath     string `json:"source_path"`
	EnabledPrefix  string `json:"enabled_prefix"`
	DisabledPrefix string `json:"disabled_prefix"`
	ForeignPrefix  string `json:"foreign_prefix"`
	Policy         string `json:"policy"`
	Reason         string `json:"reason"`
}

func loadModlistFormatLock(root string) (ModlistFormatLock, error) {
	var l ModlistFormatLock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-mo2-modlist-format-lock.json"), 1024*1024, &l, true); err != nil {
		return l, err
	}
	if l.SchemaVersion != "modops.v450-mo2-modlist-format-lock.v1" ||
		l.Repository != "ModOrganizer2/modorganizer" ||
		l.CommitSHA != "4907704797c66b64aab98a8bc4643109e784633e" ||
		l.SourcePath != "src/profile.cpp" ||
		l.EnabledPrefix != "+" || l.DisabledPrefix != "-" || l.ForeignPrefix != "*" ||
		l.Policy != "ACCEPT_ONLY_OFFICIAL_WRITER_PREFIXES_FAIL_CLOSED_ON_UNKNOWN_PREFIX" {
		return l, errors.New("MO2 modlist format lock mismatch")
	}
	return l, nil
}

func LoadPolicy(root string) (Policy, error) {
	var p Policy
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-activation-policy.json"), 1024*1024, &p, true); err != nil {
		return p, err
	}
	if p.SchemaVersion != "modops.v450-activation-policy.v1" || p.Phase != "ACTIVATION_TARGET_PREFLIGHT" || p.QualificationModPrefix != "_ModOpsActivationQualification-" || p.FormalProfileWriteAuthorized || p.ModActivationAuthorized || p.LootApplyAuthorized || p.CandidateSortAuthorized {
		return p, errors.New("v4.5.0 activation policy boundary mismatch")
	}
	for _, h := range []string{p.LootBridge.LootCLISHA256, p.LootBridge.LiblootSHA256, p.LootBridge.Qt6CoreSHA256} {
		if len(h) != 64 {
			return p, errors.New("v4.5.0 activation policy contains invalid SHA-256")
		}
	}
	if p.LootBridge.LootCLIVersion != "1.8.0" || p.LootBridge.LiblootVersion != "0.29.6" || p.LootBridge.RequiredContractString != "pluginListOutputPath" {
		return p, errors.New("v4.5.0 LOOT bridge policy mismatch")
	}
	return p, nil
}

func Run(root string) (Report, error) {
	p, err := LoadPolicy(root)
	if err != nil {
		return Report{}, err
	}
	r := Report{SchemaVersion: "modops.v450-activation-target-preflight.v1", Version: buildinfo.Version, GeneratedAt: time.Now().UTC(), Phase: p.Phase, FormalProfileWriteAuthorized: false, ModActivationAuthorized: false, LootApplySetLoadOrderAuthorized: false, CandidateSortExecutionAuthorized: false, RealMO2WriteAttempted: false, FormalProfileWriteAttempted: false, ModActivationAttempted: false, CloudCallsMade: false}
	inv := discovery.Discover(discovery.Options{PackageRoot: root, ProbeLoopback: false, ProbeCLIHelp: false, HashModelFiles: false, MaxModelFiles: 4, MaxFilesPerModelRoot: 32, MaxScanDepth: 2})
	if !inv.Game.IdentityComplete {
		return r, fmt.Errorf("real MO2 identity incomplete: %v", inv.Game.Problems)
	}
	staging, err := os.MkdirTemp("", "modops-v450-activation-preflight-*")
	if err != nil {
		return r, err
	}
	defer os.RemoveAll(staging)
	prep, err := modarchive.Prepare(filepath.Join(root, "fixtures", "v440", "synthetic-harmless-mod.zip"), filepath.Join(staging, "archive"))
	if err != nil {
		return r, err
	}
	before, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: inv.Game.GameRoot, MO2Root: inv.Game.MO2Root, ProfileName: inv.Game.SelectedProfile, ProfileRoot: inv.Game.ProfileRoot, ModsRoot: inv.Game.Paths["mods"], OverwriteRoot: inv.Game.Paths["overwrite"], Archive: prep})
	if err != nil {
		return r, err
	}
	r.BeforeTarget = before
	r.GameRoot, r.MO2Root, r.ProfileName, r.ProfileRoot, r.ModsRoot, r.OverwriteRoot = before.GameRoot, before.MO2Root, before.ProfileName, before.ProfileRoot, before.ModsRoot, before.OverwriteRoot
	id := strings.ToLower(hashx.String(strings.ToLower(before.MO2Root) + "|" + strings.ToLower(before.ProfileRoot) + "|v450rc3")[:12])
	r.QualificationModName = p.QualificationModPrefix + id
	r.QualificationModPath = filepath.Join(before.ModsRoot, r.QualificationModName)
	if !pathWithin(before.ModsRoot, r.QualificationModPath) {
		return r, errors.New("qualification MOD path escaped canonical mods root")
	}
	_, statErr := os.Lstat(r.QualificationModPath)
	r.QualificationModAbsent = os.IsNotExist(statErr)
	if !r.QualificationModAbsent {
		return r, errors.New("planned activation qualification MOD path already exists")
	}
	r.ProspectiveModlistEntry = "+" + r.QualificationModName
	r.Modlist, err = inspectModlist(filepath.Join(before.ProfileRoot, "modlist.txt"), r.QualificationModName)
	if err != nil {
		return r, err
	}
	r.ProspectiveModlistEntryAbsent = !modlistMentions(r.Modlist.Path, r.QualificationModName)
	if !r.ProspectiveModlistEntryAbsent {
		return r, errors.New("formal modlist already mentions qualification MOD")
	}
	r.Plugins, err = inspectPluginList(filepath.Join(before.ProfileRoot, "plugins.txt"), true)
	if err != nil {
		return r, err
	}
	r.LoadOrder, err = inspectPluginList(filepath.Join(before.ProfileRoot, "loadorder.txt"), false)
	if err != nil {
		return r, err
	}
	if len(r.Modlist.DuplicateNames)+len(r.Modlist.ParseProblems)+len(r.Plugins.DuplicateNames)+len(r.Plugins.ParseProblems)+len(r.LoadOrder.DuplicateNames)+len(r.LoadOrder.ParseProblems) != 0 {
		return r, errors.New("profile list uniqueness/parse gate failed")
	}
	r.ProspectiveFormalWriteSet = []string{filepath.Join(before.ProfileRoot, "modlist.txt")}
	r.ProspectiveFormalWriteSetCount = 1
	r.LootBridge, err = verifyLootBridge(before.MO2Root, p)
	if err != nil {
		return r, err
	}
	after, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{Version: buildinfo.Version, GameRoot: inv.Game.GameRoot, MO2Root: inv.Game.MO2Root, ProfileName: inv.Game.SelectedProfile, ProfileRoot: inv.Game.ProfileRoot, ModsRoot: inv.Game.Paths["mods"], OverwriteRoot: inv.Game.Paths["overwrite"], Archive: prep})
	if err != nil {
		return r, err
	}
	r.AfterTarget = after
	r.ProtectedTargetsUnchanged = before.FormalProfileSnapshot.Digest == after.FormalProfileSnapshot.Digest && before.OverwriteSnapshot.Digest == after.OverwriteSnapshot.Digest && before.ModsTopLevelInventory.Digest == after.ModsTopLevelInventory.Digest && strings.EqualFold(before.ModOrganizerExe.SHA256, after.ModOrganizerExe.SHA256) && strings.EqualFold(before.ModOrganizerIni.SHA256, after.ModOrganizerIni.SHA256)
	if !r.ProtectedTargetsUnchanged {
		return r, errors.New("protected target drift during activation preflight")
	}
	r.Passed = r.QualificationModAbsent && r.ProspectiveModlistEntryAbsent && r.LootBridge.Passed && before.ProcessInventory.Evaluated && len(before.ProcessInventory.ActiveBlocked) == 0 && after.ProcessInventory.Evaluated && len(after.ProcessInventory.ActiveBlocked) == 0
	if !r.Passed {
		return r, errors.New("activation target preflight did not pass")
	}
	return r, nil
}

func verifyLootBridge(mo2 string, p Policy) (LootBridgeReport, error) {
	r := LootBridgeReport{ExpectedLootCLIVersion: p.LootBridge.LootCLIVersion, ExpectedLiblootVersion: p.LootBridge.LiblootVersion, CandidateSortExecuted: false, LoadOrderApplied: false}
	lootDir := filepath.Join(mo2, "loot")
	var err error
	if r.LootCLI, err = captureFile(filepath.Join(lootDir, "lootcli.exe")); err != nil {
		return r, fmt.Errorf("lootcli.exe: %w", err)
	}
	if r.Libloot, err = captureFile(filepath.Join(lootDir, "libloot.dll")); err != nil {
		return r, fmt.Errorf("libloot.dll: %w", err)
	}
	if r.Qt6Core, err = captureFile(filepath.Join(lootDir, "Qt6Core.dll")); err != nil {
		return r, fmt.Errorf("Qt6Core.dll: %w", err)
	}
	if !strings.EqualFold(r.LootCLI.SHA256, p.LootBridge.LootCLISHA256) || !strings.EqualFold(r.Libloot.SHA256, p.LootBridge.LiblootSHA256) || !strings.EqualFold(r.Qt6Core.SHA256, p.LootBridge.Qt6CoreSHA256) {
		return r, errors.New("accepted LOOT bridge byte identity mismatch")
	}
	data, err := os.ReadFile(r.LootCLI.Path)
	if err != nil {
		return r, err
	}
	r.PluginListOutputPathString = bytes.Contains(data, []byte(p.LootBridge.RequiredContractString))
	if !r.PluginListOutputPathString {
		return r, errors.New("lootcli pluginListOutputPath contract string missing")
	}
	r.Passed = true
	return r, nil
}

func captureFile(path string) (FileIdentity, error) {
	abs, info, err := filex.RequireRegular(path)
	if err != nil {
		return FileIdentity{}, err
	}
	h, err := hashx.FileStable(abs, 3)
	if err != nil {
		return FileIdentity{}, err
	}
	return FileIdentity{Path: abs, SizeBytes: info.Size(), SHA256: strings.ToUpper(h.SHA256)}, nil
}

func inspectModlist(path, candidate string) (ListStats, error) {
	abs, _, err := filex.RequireRegular(path)
	if err != nil {
		return ListStats{}, err
	}
	h, err := hashx.FileStable(abs, 3)
	if err != nil {
		return ListStats{}, err
	}
	data, err := os.ReadFile(abs)
	if err != nil {
		return ListStats{}, err
	}
	r := ListStats{Path: abs, SHA256: strings.ToUpper(h.SHA256)}
	seen := map[string]string{}
	for i, line := range strings.Split(strings.ReplaceAll(string(data), "\r\n", "\n"), "\n") {
		line = strings.TrimSpace(strings.TrimPrefix(line, "\ufeff"))
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		if len(line) < 2 || (line[0] != '+' && line[0] != '-' && line[0] != '*') {
			prefix := byte(0)
			if len(line) > 0 {
				prefix = line[0]
			}
			r.ParseProblems = append(r.ParseProblems, fmt.Sprintf("line %d unsupported MOD state prefix %q; expected +, -, or *", i+1, prefix))
			continue
		}
		name := strings.TrimSpace(line[1:])
		if name == "" {
			r.ParseProblems = append(r.ParseProblems, fmt.Sprintf("line %d empty MOD name", i+1))
			continue
		}
		key := strings.ToLower(name)
		if prior, ok := seen[key]; ok {
			r.DuplicateNames = append(r.DuplicateNames, prior+" / "+name)
		} else {
			seen[key] = name
		}
		r.EntryCount++
		switch line[0] {
		case '+':
			r.EnabledCount++
		case '-':
			r.DisabledCount++
		case '*':
			r.ForeignCount++
		}
	}
	sort.Strings(r.DuplicateNames)
	return r, nil
}

func inspectPluginList(path string, allowStar bool) (ListStats, error) {
	abs, _, err := filex.RequireRegular(path)
	if err != nil {
		return ListStats{}, err
	}
	h, err := hashx.FileStable(abs, 3)
	if err != nil {
		return ListStats{}, err
	}
	data, err := os.ReadFile(abs)
	if err != nil {
		return ListStats{}, err
	}
	r := ListStats{Path: abs, SHA256: strings.ToUpper(h.SHA256)}
	seen := map[string]string{}
	for i, line := range strings.Split(strings.ReplaceAll(string(data), "\r\n", "\n"), "\n") {
		line = strings.TrimSpace(strings.TrimPrefix(line, "\ufeff"))
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		if allowStar && strings.HasPrefix(line, "*") {
			line = strings.TrimSpace(line[1:])
			r.EnabledCount++
		}
		if line == "" {
			r.ParseProblems = append(r.ParseProblems, fmt.Sprintf("line %d empty plugin", i+1))
			continue
		}
		lower := strings.ToLower(line)
		if !(strings.HasSuffix(lower, ".esp") || strings.HasSuffix(lower, ".esm") || strings.HasSuffix(lower, ".esl")) {
			r.ParseProblems = append(r.ParseProblems, fmt.Sprintf("line %d unsupported plugin extension: %s", i+1, line))
			continue
		}
		key := strings.ToLower(line)
		if prior, ok := seen[key]; ok {
			r.DuplicateNames = append(r.DuplicateNames, prior+" / "+line)
		} else {
			seen[key] = line
		}
		r.EntryCount++
	}
	sort.Strings(r.DuplicateNames)
	return r, nil
}

func modlistMentions(path, candidate string) bool {
	data, err := os.ReadFile(path)
	if err != nil {
		return true
	}
	want := strings.ToLower(candidate)
	for _, line := range strings.Split(strings.ReplaceAll(string(data), "\r\n", "\n"), "\n") {
		line = strings.TrimSpace(strings.TrimPrefix(line, "\ufeff"))
		if len(line) > 1 && (line[0] == '+' || line[0] == '-' || line[0] == '*') && strings.ToLower(strings.TrimSpace(line[1:])) == want {
			return true
		}
	}
	return false
}

func pathWithin(root, path string) bool {
	rr, _ := filepath.Abs(root)
	pp, _ := filepath.Abs(path)
	rel, err := filepath.Rel(rr, pp)
	return err == nil && rel != ".." && !strings.HasPrefix(rel, ".."+string(os.PathSeparator))
}

func VerifyContracts(root string) error {
	if _, err := LoadPolicy(root); err != nil {
		return err
	}
	if _, err := loadModlistFormatLock(root); err != nil {
		return err
	}
	qp, err := loadQualificationPolicy(root)
	if err != nil {
		return err
	}
	if _, err := loadFailurePolicy(root); err != nil {
		return err
	}
	fixture := filepath.Join(root, filepath.FromSlash(qp.PackageLocalFixture.RelativePath))
	id, err := modarchive.CaptureIdentity(fixture)
	if err != nil {
		return err
	}
	if id.Filename != qp.PackageLocalFixture.Filename || id.SizeBytes != qp.PackageLocalFixture.SizeBytes || !strings.EqualFold(id.SHA256, qp.PackageLocalFixture.SHA256) || !id.Stable {
		return errors.New("isolated activation qualification fixture identity mismatch")
	}
	return nil
}
func (r Report) JSONBytes() ([]byte, error) { return json.MarshalIndent(r, "", "  ") }
func (r Report) Markdown() string {
	var b strings.Builder
	fmt.Fprintf(&b, "# v4.5.0 RC3 Activation Target Preflight\n\n- Passed: `%t`\n- MO2: `%s`\n- Profile: `%s`\n- Qualification MOD: `%s` (absent=%t)\n- Prospective modlist entry: `%s` (absent=%t)\n- Formal write-set count: `%d`\n- LOOT bridge bytes: `%t`\n- Candidate sort executed: `false`\n- Protected targets unchanged: `%t`\n- Formal Profile write authorised: `false`\n- MOD activation authorised: `false`\n", r.Passed, r.MO2Root, r.ProfileRoot, r.QualificationModName, r.QualificationModAbsent, r.ProspectiveModlistEntry, r.ProspectiveModlistEntryAbsent, r.ProspectiveFormalWriteSetCount, r.LootBridge.Passed, r.ProtectedTargetsUnchanged)
	return b.String()
}
