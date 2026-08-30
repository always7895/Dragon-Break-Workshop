package modarchive

import (
	"archive/zip"
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/procctl"
)

const (
	MaxArchiveEntries       = 4096
	MaxArchiveBytes   int64 = 512 * 1024 * 1024
	MaxEntryBytes     int64 = 256 * 1024 * 1024
	MaxExpansionRatio int64 = 200
)

type Identity struct {
	Path            string `json:"path"`
	Filename        string `json:"filename"`
	SizeBytes       int64  `json:"size_bytes"`
	SHA256          string `json:"sha256"`
	ModTimeUnixNano int64  `json:"mod_time_unix_nano"`
	Stable          bool   `json:"stable"`
}

type Entry struct {
	ArchivePath     string `json:"archive_path"`
	SizeBytes       int64  `json:"size_bytes"`
	CompressedBytes int64  `json:"compressed_bytes,omitempty"`
	Directory       bool   `json:"directory"`
}

type PlanEntry struct {
	ArchivePath string `json:"archive_path"`
	TargetPath  string `json:"target_path"`
	SizeBytes   int64  `json:"size_bytes"`
}

type Plan struct {
	SchemaVersion string      `json:"schema_version"`
	ArchiveType   string      `json:"archive_type"`
	Layout        string      `json:"layout"`
	StripPrefix   string      `json:"strip_prefix,omitempty"`
	Entries       []PlanEntry `json:"entries"`
	TotalBytes    int64       `json:"total_bytes"`
	ASCIIOnly     bool        `json:"ascii_only"`
	FailClosed    bool        `json:"fail_closed"`
	Problems      []string    `json:"problems,omitempty"`
}

type Prepared struct {
	IdentityBefore  Identity `json:"identity_before"`
	IdentityAfter   Identity `json:"identity_after"`
	Plan            Plan     `json:"plan"`
	StagingRoot     string   `json:"staging_root"`
	SevenZip        string   `json:"seven_zip,omitempty"`
	SevenZipVersion string   `json:"seven_zip_version,omitempty"`
}

func CaptureIdentity(path string) (Identity, error) {
	abs, info, err := filex.RequireRegular(path)
	if err != nil {
		return Identity{}, err
	}
	stable, err := hashx.FileStable(abs, 3)
	if err != nil {
		return Identity{}, err
	}
	return Identity{
		Path: abs, Filename: filepath.Base(abs), SizeBytes: info.Size(),
		SHA256: strings.ToUpper(stable.SHA256), ModTimeUnixNano: info.ModTime().UnixNano(),
		Stable: stable.PathIdentityStable,
	}, nil
}

func sameIdentity(a, b Identity) bool {
	return a.Path == b.Path && a.SizeBytes == b.SizeBytes && strings.EqualFold(a.SHA256, b.SHA256) &&
		a.ModTimeUnixNano == b.ModTimeUnixNano && a.Stable && b.Stable
}

// SameContentIdentity is the cross-package archive lock. Host extraction path and
// filesystem mtime are deliberately excluded because repackaging/extraction may
// change them without changing the accepted archive bytes. They remain part of
// sameIdentity(), which is used to prove that one concrete source file did not
// change during a single preflight/transaction.
func SameContentIdentity(a, b Identity) bool {
	return validContentIdentity(a) && validContentIdentity(b) &&
		strings.EqualFold(a.Filename, b.Filename) && a.SizeBytes == b.SizeBytes &&
		strings.EqualFold(a.SHA256, b.SHA256) && a.Stable && b.Stable
}

var archiveContentSHA256RE = regexp.MustCompile(`\A[0-9A-Fa-f]{64}\z`)

func validContentIdentity(id Identity) bool {
	if !id.Stable || id.SizeBytes <= 0 || id.Filename == "" || strings.TrimSpace(id.Filename) != id.Filename {
		return false
	}
	if strings.Contains(id.Filename, "/") {
		return false
	}
	if clean, err := filex.ValidatePortableRelative(id.Filename); err != nil || clean != id.Filename {
		return false
	}
	ext := strings.ToLower(filepath.Ext(id.Filename))
	if ext != ".zip" && ext != ".7z" {
		return false
	}
	return archiveContentSHA256RE.MatchString(id.SHA256)
}

// SameInstallPlan binds the accepted content bytes to the exact deterministic
// extraction/install interpretation that was qualified by the target preflight.
func SameInstallPlan(a, b Plan) bool {
	return reflect.DeepEqual(a, b)
}

func Prepare(path, stagingRoot string) (Prepared, error) {
	var out Prepared
	before, err := CaptureIdentity(path)
	if err != nil {
		return out, err
	}
	out.IdentityBefore = before
	out.StagingRoot = stagingRoot
	ext := strings.ToLower(filepath.Ext(before.Filename))
	if err := os.Mkdir(stagingRoot, 0o700); err != nil {
		return out, err
	}
	switch ext {
	case ".zip":
		entries, err := inspectZIP(before.Path)
		if err != nil {
			return out, err
		}
		plan, err := BuildPlan("ZIP", entries)
		if err != nil {
			return out, err
		}
		out.Plan = plan
		if err := extractZIP(before.Path, stagingRoot, entries); err != nil {
			return out, err
		}
	case ".7z":
		tool, version, err := findSevenZip()
		if err != nil {
			return out, err
		}
		out.SevenZip, out.SevenZipVersion = tool, version
		entries, err := inspect7z(before.Path, tool)
		if err != nil {
			return out, err
		}
		plan, err := BuildPlan("7Z", entries)
		if err != nil {
			return out, err
		}
		out.Plan = plan
		if err := extract7z(before.Path, stagingRoot, tool); err != nil {
			return out, err
		}
	default:
		return out, fmt.Errorf("unsupported archive extension: %s", ext)
	}
	if err := verifyStaging(stagingRoot, out.Plan); err != nil {
		return out, err
	}
	after, err := CaptureIdentity(path)
	if err != nil {
		return out, err
	}
	out.IdentityAfter = after
	if !sameIdentity(before, after) {
		return out, errors.New("archive identity changed during preflight/extraction")
	}
	return out, nil
}

func BuildPlan(archiveType string, entries []Entry) (Plan, error) {
	p := Plan{SchemaVersion: "modops.v440-archive-install-plan.v1", ArchiveType: archiveType, ASCIIOnly: true, FailClosed: true}
	var files []Entry
	for _, e := range entries {
		if !e.Directory {
			files = append(files, e)
		}
	}
	if len(files) == 0 {
		return p, errors.New("archive contains no regular files")
	}
	for _, e := range files {
		if !isASCII(e.ArchivePath) {
			return p, fmt.Errorf("non-ASCII archive path rejected in RC1: %s", e.ArchivePath)
		}
		low := strings.ToLower(e.ArchivePath)
		if strings.Contains(low, "fomod/") || strings.HasPrefix(low, "fomod/") || strings.HasSuffix(low, "/fomod") {
			return p, errors.New("FOMOD archive is ambiguous in RC1 and is rejected")
		}
		base := strings.ToLower(filepath.Base(filepath.FromSlash(e.ArchivePath)))
		for _, ext := range []string{".exe", ".msi", ".bat", ".cmd", ".ps1"} {
			if strings.HasSuffix(base, ext) {
				return p, fmt.Errorf("executable/script payload rejected in RC1: %s", e.ArchivePath)
			}
		}
	}

	strip, layout, err := detectLayout(files)
	if err != nil {
		return p, err
	}
	p.StripPrefix, p.Layout = strip, layout
	seen := map[string]string{}
	for _, e := range files {
		target := strings.TrimPrefix(e.ArchivePath, strip)
		target = strings.TrimPrefix(target, "/")
		clean, err := validateArchivePath(target)
		if err != nil {
			return p, err
		}
		key := strings.ToLower(clean)
		if prior, ok := seen[key]; ok {
			return p, fmt.Errorf("case-insensitive target collision: %s and %s", prior, clean)
		}
		seen[key] = clean
		p.Entries = append(p.Entries, PlanEntry{ArchivePath: e.ArchivePath, TargetPath: clean, SizeBytes: e.SizeBytes})
		p.TotalBytes += e.SizeBytes
	}
	sort.Slice(p.Entries, func(i, j int) bool { return p.Entries[i].TargetPath < p.Entries[j].TargetPath })
	if p.TotalBytes > MaxArchiveBytes {
		return p, errors.New("archive total bytes exceed RC1 bound")
	}
	return p, nil
}

func detectLayout(files []Entry) (string, string, error) {
	allData := true
	for _, e := range files {
		if !strings.HasPrefix(strings.ToLower(e.ArchivePath), "data/") {
			allData = false
			break
		}
	}
	if allData {
		return "Data/", "DATA_FOLDER", nil
	}

	top := ""
	wrapperData := true
	for _, e := range files {
		parts := strings.Split(e.ArchivePath, "/")
		if len(parts) < 3 {
			wrapperData = false
			break
		}
		if top == "" {
			top = parts[0]
		}
		if parts[0] != top || !strings.EqualFold(parts[1], "Data") {
			wrapperData = false
			break
		}
	}
	if wrapperData && top != "" {
		return top + "/Data/", "SINGLE_WRAPPER_DATA_FOLDER", nil
	}

	allowedDirs := map[string]bool{
		"meshes": true, "textures": true, "scripts": true, "skse": true, "interface": true,
		"sound": true, "music": true, "strings": true, "seq": true, "video": true,
		"shadersfx": true, "grass": true, "actors": true, "dialogueviews": true,
		"materials": true, "source": true,
	}
	direct := true
	for _, e := range files {
		parts := strings.Split(e.ArchivePath, "/")
		if len(parts) > 1 {
			if !allowedDirs[strings.ToLower(parts[0])] {
				direct = false
				break
			}
			continue
		}
		ext := strings.ToLower(filepath.Ext(e.ArchivePath))
		if ext != ".esp" && ext != ".esm" && ext != ".esl" && ext != ".bsa" {
			direct = false
			break
		}
	}
	if direct {
		return "", "DIRECT_DATA_CONTENTS", nil
	}
	return "", "", errors.New("archive layout is ambiguous; RC1 accepts only Data/, single-wrapper/Data/, or direct Data contents")
}

func validateArchivePath(raw string) (string, error) {
	if !isASCII(raw) {
		return "", fmt.Errorf("non-ASCII archive path rejected in RC1: %s", raw)
	}
	raw = strings.TrimSuffix(raw, "/")
	return filex.ValidatePortableRelative(raw)
}

func isASCII(s string) bool {
	for _, r := range s {
		if r > 0x7f {
			return false
		}
	}
	return true
}

func inspectZIP(path string) ([]Entry, error) {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return nil, err
	}
	defer zr.Close()
	if len(zr.File) == 0 || len(zr.File) > MaxArchiveEntries {
		return nil, fmt.Errorf("ZIP entry count outside 1..%d", MaxArchiveEntries)
	}
	seen := map[string]string{}
	var total int64
	var out []Entry
	for _, f := range zr.File {
		raw := strings.ReplaceAll(f.Name, "\\", "/")
		dir := strings.HasSuffix(raw, "/")
		cleanRaw := strings.TrimSuffix(raw, "/")
		if cleanRaw == "" {
			continue
		}
		clean, err := validateArchivePath(cleanRaw)
		if err != nil {
			return nil, err
		}
		key := strings.ToLower(clean)
		if prior, ok := seen[key]; ok {
			return nil, fmt.Errorf("case-insensitive ZIP collision: %s and %s", prior, clean)
		}
		seen[key] = clean
		mode := f.Mode()
		if mode&os.ModeSymlink != 0 || (!dir && !mode.IsRegular()) {
			return nil, fmt.Errorf("symlink/special ZIP entry rejected: %s", clean)
		}
		size, comp := int64(f.UncompressedSize64), int64(f.CompressedSize64)
		if size < 0 || size > MaxEntryBytes {
			return nil, fmt.Errorf("ZIP entry size outside bound: %s", clean)
		}
		if !dir {
			total += size
			if total > MaxArchiveBytes {
				return nil, errors.New("ZIP total expansion exceeds bound")
			}
			if comp > 0 && size/comp > MaxExpansionRatio {
				return nil, fmt.Errorf("ZIP expansion ratio exceeds bound: %s", clean)
			}
		}
		out = append(out, Entry{ArchivePath: clean, SizeBytes: size, CompressedBytes: comp, Directory: dir})
	}
	return out, nil
}

func extractZIP(path, dest string, entries []Entry) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	allowed := map[string]Entry{}
	for _, e := range entries {
		allowed[e.ArchivePath] = e
	}
	rootAbs, _ := filepath.Abs(dest)
	rootPrefix := strings.TrimRight(rootAbs, "/\\") + string(os.PathSeparator)
	for _, f := range zr.File {
		raw := strings.TrimSuffix(strings.ReplaceAll(f.Name, "\\", "/"), "/")
		if raw == "" {
			continue
		}
		e, ok := allowed[raw]
		if !ok {
			return fmt.Errorf("ZIP entry changed between inspection and extraction: %s", raw)
		}
		full, err := filepath.Abs(filepath.Join(dest, filepath.FromSlash(raw)))
		if err != nil {
			return err
		}
		if !strings.HasPrefix(strings.ToLower(full), strings.ToLower(rootPrefix)) {
			return fmt.Errorf("ZIP traversal detected: %s", raw)
		}
		if e.Directory {
			if err := os.MkdirAll(full, 0o700); err != nil {
				return err
			}
			continue
		}
		if err := os.MkdirAll(filepath.Dir(full), 0o700); err != nil {
			return err
		}
		in, err := f.Open()
		if err != nil {
			return err
		}
		out, err := os.OpenFile(full, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
		if err != nil {
			in.Close()
			return err
		}
		n, copyErr := io.Copy(out, io.LimitReader(in, MaxEntryBytes+1))
		syncErr := out.Sync()
		closeErr := out.Close()
		in.Close()
		if copyErr != nil {
			return copyErr
		}
		if syncErr != nil {
			return syncErr
		}
		if closeErr != nil {
			return closeErr
		}
		if n != e.SizeBytes {
			return fmt.Errorf("ZIP extracted size mismatch: %s", raw)
		}
	}
	return nil
}

var sevenZipVersionRE = regexp.MustCompile(`(?i)7-Zip\s+([0-9]+)\.([0-9]+)`)

func findSevenZip() (string, string, error) {
	candidates := []string{"7z.exe", "7zz.exe", "7z", "7zz"}
	if pf := os.Getenv("ProgramFiles"); pf != "" {
		candidates = append(candidates, filepath.Join(pf, "7-Zip", "7z.exe"))
	}
	if pf := os.Getenv("ProgramFiles(x86)"); pf != "" {
		candidates = append(candidates, filepath.Join(pf, "7-Zip", "7z.exe"))
	}
	for _, c := range candidates {
		p := c
		if !strings.ContainsAny(c, "/\\") {
			q, err := exec.LookPath(c)
			if err != nil {
				continue
			}
			p = q
		}
		b, err := exec.Command(p, "i").CombinedOutput()
		if err != nil {
			continue
		}
		m := sevenZipVersionRE.FindSubmatch(b)
		if len(m) != 3 {
			continue
		}
		maj, _ := strconv.Atoi(string(m[1]))
		min, _ := strconv.Atoi(string(m[2]))
		if maj < 25 || (maj == 25 && min < 1) {
			return "", "", fmt.Errorf("7-Zip >=25.01 required for RC1 secure 7z extraction; observed %d.%02d", maj, min)
		}
		return p, fmt.Sprintf("%d.%02d", maj, min), nil
	}
	return "", "", errors.New("7-Zip >=25.01 executable not found; .7z input fails closed")
}

func inspect7z(path, tool string) ([]Entry, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, tool, "l", "-slt", "-ba", "-sccUTF-8", path)
	var stdout, stderr bytes.Buffer
	cmd.Stdout, cmd.Stderr = &stdout, &stderr
	report, err := procctl.RunWithReport(ctx, cmd)
	if err != nil {
		return nil, fmt.Errorf("7z list failed: %v stderr=%s", err, limitString(stderr.String(), 2048))
	}
	if !report.ProcessTreeClean {
		return nil, errors.New("7z list process tree not clean")
	}
	records := parseSLT(stdout.String())
	if len(records) == 0 || len(records) > MaxArchiveEntries {
		return nil, errors.New("7z listing entry count outside bound")
	}
	seen := map[string]string{}
	var total int64
	var out []Entry
	for _, r := range records {
		raw := strings.ReplaceAll(strings.TrimSpace(r["Path"]), "\\", "/")
		if raw == "" {
			continue
		}
		clean, err := validateArchivePath(strings.TrimSuffix(raw, "/"))
		if err != nil {
			return nil, err
		}
		key := strings.ToLower(clean)
		if prior, ok := seen[key]; ok {
			return nil, fmt.Errorf("case-insensitive 7z collision: %s and %s", prior, clean)
		}
		seen[key] = clean
		if strings.TrimSpace(r["Symbolic Link"]) != "" || strings.TrimSpace(r["Hard Link"]) != "" {
			return nil, fmt.Errorf("7z link entry rejected: %s", clean)
		}
		dir := strings.EqualFold(strings.TrimSpace(r["Folder"]), "+")
		var size, packed int64
		if s := strings.TrimSpace(r["Size"]); s != "" {
			size, err = strconv.ParseInt(s, 10, 64)
			if err != nil {
				return nil, err
			}
		}
		if s := strings.TrimSpace(r["Packed Size"]); s != "" {
			packed, _ = strconv.ParseInt(s, 10, 64)
		}
		if !dir {
			if size < 0 || size > MaxEntryBytes {
				return nil, fmt.Errorf("7z entry size outside bound: %s", clean)
			}
			total += size
			if total > MaxArchiveBytes {
				return nil, errors.New("7z total expansion exceeds bound")
			}
			if packed > 0 && size/packed > MaxExpansionRatio {
				return nil, fmt.Errorf("7z expansion ratio exceeds bound: %s", clean)
			}
		}
		out = append(out, Entry{ArchivePath: clean, SizeBytes: size, CompressedBytes: packed, Directory: dir})
	}
	return out, nil
}

func extract7z(path, dest, tool string) error {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, tool, "x", "-y", "-bb0", "-bd", "-sccUTF-8", "-o"+dest, path)
	var stdout, stderr bytes.Buffer
	cmd.Stdout, cmd.Stderr = &stdout, &stderr
	report, err := procctl.RunWithReport(ctx, cmd)
	if err != nil {
		return fmt.Errorf("7z extract failed: %v stdout=%s stderr=%s", err, limitString(stdout.String(), 2048), limitString(stderr.String(), 2048))
	}
	if !report.ProcessTreeClean {
		return errors.New("7z extraction process tree not clean")
	}
	_, err = filex.WalkRegularFiles(dest)
	return err
}

func parseSLT(text string) []map[string]string {
	var records []map[string]string
	cur := map[string]string{}
	scanner := bufio.NewScanner(strings.NewReader(strings.ReplaceAll(text, "\r\n", "\n")))
	scanner.Buffer(make([]byte, 4096), 4*1024*1024)
	flush := func() {
		if len(cur) > 0 {
			records = append(records, cur)
			cur = map[string]string{}
		}
	}
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if line == "" {
			flush()
			continue
		}
		if i := strings.Index(line, " = "); i > 0 {
			cur[strings.TrimSpace(line[:i])] = strings.TrimSpace(line[i+3:])
		}
	}
	flush()
	return records
}

func verifyStaging(root string, p Plan) error {
	files, err := filex.WalkRegularFiles(root)
	if err != nil {
		return err
	}
	actual := map[string]bool{}
	for _, f := range files {
		actual[f] = true
	}
	expected := map[string]bool{}
	for _, e := range p.Entries {
		expected[e.ArchivePath] = true
		if !actual[e.ArchivePath] {
			return fmt.Errorf("staging missing archive file: %s", e.ArchivePath)
		}
	}
	for f := range actual {
		if !expected[f] {
			return fmt.Errorf("staging contains unexpected file: %s", f)
		}
	}
	return nil
}

func limitString(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n]
}

func (p Plan) MarshalCanonical() ([]byte, error) { return json.Marshal(p) }
