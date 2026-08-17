package supervisor

import (
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
)

const defaultSnapshotRetries = 3

type directoryMetadataRecord struct {
	Path            string
	Mode            uint32
	ModTimeUnixNano int64
}

// CaptureSnapshots keeps the legacy API while using stable reads by default.
func CaptureSnapshots(targets []ResolvedProtected) SnapshotSet {
	return CaptureSnapshotsWithRetries(targets, defaultSnapshotRetries)
}

// CaptureSnapshotsWithRetries captures every protected target using same-handle
// file hashing and a whole-tree before/after inventory check. A snapshot that
// cannot be proven stable is retained as evidence with Problems and Stable=false.
func CaptureSnapshotsWithRetries(targets []ResolvedProtected, retries int) SnapshotSet {
	if retries < 1 {
		retries = 1
	}
	set := SnapshotSet{CapturedAt: time.Now().UTC()}
	for _, target := range targets {
		set.Targets = append(set.Targets, captureTargetStable(target, retries))
	}
	return set
}

func captureTargetStable(target ResolvedProtected, retries int) TargetSnapshot {
	var last TargetSnapshot
	for attempt := 1; attempt <= retries; attempt++ {
		snapshot, retry := captureTargetOnce(target, attempt)
		last = snapshot
		if !retry {
			return snapshot
		}
		if attempt < retries {
			time.Sleep(time.Duration(attempt) * 10 * time.Millisecond)
		}
	}
	if len(last.Problems) == 0 {
		last.Problems = append(last.Problems, "protected target did not produce a stable snapshot")
	}
	last.Stable = false
	return last
}

func captureTargetOnce(target ResolvedProtected, attempt int) (TargetSnapshot, bool) {
	s := TargetSnapshot{
		ID: target.ID, Kind: target.Kind, Path: target.ResolvedPath,
		CaptureAttempts: attempt, Implicit: target.Implicit,
	}
	info, err := os.Lstat(target.ResolvedPath)
	if err != nil {
		if os.IsNotExist(err) {
			s.Stable = true
			if target.Required {
				s.Problems = append(s.Problems, "required protected target is missing")
			}
			return s, false
		}
		s.Problems = append(s.Problems, err.Error())
		return s, false
	}
	if info.Mode()&os.ModeSymlink != 0 {
		s.Problems = append(s.Problems, "protected target is a symlink")
		return s, false
	}
	s.Exists = true
	if target.Kind == "FILE" {
		return captureProtectedFile(target, s)
	}
	return captureProtectedTree(target, s)
}

func captureProtectedFile(target ResolvedProtected, s TargetSnapshot) (TargetSnapshot, bool) {
	abs, info, err := filex.RequireRegular(target.ResolvedPath)
	if err != nil {
		s.Problems = append(s.Problems, err.Error())
		return s, false
	}
	if info.Size() > target.MaxBytes {
		s.Problems = append(s.Problems, "protected file exceeds byte bound")
		return s, false
	}
	stable, err := hashx.FileStable(abs, 1)
	if err != nil {
		s.Problems = append(s.Problems, err.Error())
		return s, true
	}
	s.FileCount = 1
	s.TotalBytes = stable.Size
	s.Files = []FileRecord{{
		Path: filepath.Base(abs), Size: stable.Size, SHA256: stable.SHA256,
		ModTimeUnixNano: stable.ModTimeUnixNano, Mode: uint32(stable.Mode), StableReadAttempts: stable.Attempts,
	}}
	s.Fingerprint = fingerprintContentRecords(s.Files)
	s.RootMode = uint32(info.Mode())
	s.RootModTimeUnixNano = info.ModTime().UnixNano()
	s.MetadataFingerprint = fingerprintMetadataRecords(s.Files, []directoryMetadataRecord{{Path: ".", Mode: s.RootMode, ModTimeUnixNano: s.RootModTimeUnixNano}})
	s.Stable = true
	return s, false
}

func captureProtectedTree(target ResolvedProtected, s TargetSnapshot) (TargetSnapshot, bool) {
	abs, rootBefore, err := filex.RequireDirectory(target.ResolvedPath)
	if err != nil {
		s.Problems = append(s.Problems, err.Error())
		return s, false
	}
	dirsBefore, err := collectDirectoryMetadata(abs)
	if err != nil {
		s.Problems = append(s.Problems, err.Error())
		return s, false
	}
	filesBefore, err := filex.WalkRegularFiles(abs)
	if err != nil {
		s.Problems = append(s.Problems, err.Error())
		return s, false
	}
	if len(filesBefore) > target.MaxFiles {
		s.Problems = append(s.Problems, "protected tree exceeds file-count bound")
		return s, false
	}
	records := make([]FileRecord, 0, len(filesBefore))
	for _, rel := range filesBefore {
		path := filepath.Join(abs, filepath.FromSlash(rel))
		stable, err := hashx.FileStable(path, 1)
		if err != nil {
			s.Problems = append(s.Problems, fmt.Sprintf("unstable protected file %s: %v", rel, err))
			return s, true
		}
		if s.TotalBytes > target.MaxBytes-stable.Size {
			s.Problems = append(s.Problems, "protected tree exceeds byte bound")
			return s, false
		}
		records = append(records, FileRecord{
			Path: rel, Size: stable.Size, SHA256: stable.SHA256,
			ModTimeUnixNano: stable.ModTimeUnixNano, Mode: uint32(stable.Mode), StableReadAttempts: stable.Attempts,
		})
		s.TotalBytes += stable.Size
	}
	filesAfter, err := filex.WalkRegularFiles(abs)
	if err != nil {
		s.Problems = append(s.Problems, err.Error())
		return s, true
	}
	dirsAfter, err := collectDirectoryMetadata(abs)
	if err != nil {
		s.Problems = append(s.Problems, err.Error())
		return s, true
	}
	_, rootAfter, err := filex.RequireDirectory(abs)
	if err != nil {
		s.Problems = append(s.Problems, err.Error())
		return s, true
	}
	if !os.SameFile(rootBefore, rootAfter) || !equalStrings(filesBefore, filesAfter) || !equalDirectoryMetadata(dirsBefore, dirsAfter) {
		s.Problems = append(s.Problems, "protected tree inventory or directory metadata changed during capture")
		return s, true
	}
	for _, record := range records {
		info, err := os.Lstat(filepath.Join(abs, filepath.FromSlash(record.Path)))
		if err != nil || !info.Mode().IsRegular() || info.Size() != record.Size || info.ModTime().UnixNano() != record.ModTimeUnixNano || uint32(info.Mode()) != record.Mode {
			s.Problems = append(s.Problems, "protected tree metadata changed during capture: "+record.Path)
			return s, true
		}
	}
	s.Files = records
	s.FileCount = len(records)
	s.Fingerprint = fingerprintContentRecords(records)
	s.RootMode = uint32(rootAfter.Mode())
	s.RootModTimeUnixNano = rootAfter.ModTime().UnixNano()
	s.MetadataFingerprint = fingerprintMetadataRecords(records, dirsAfter)
	s.Stable = true
	return s, false
}

func equalStrings(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}

func collectDirectoryMetadata(root string) ([]directoryMetadataRecord, error) {
	records := []directoryMetadataRecord{}
	err := filepath.WalkDir(root, func(path string, entry os.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if !entry.IsDir() {
			return nil
		}
		abs, info, err := filex.RequireDirectory(path)
		if err != nil {
			return err
		}
		rel, err := filepath.Rel(root, abs)
		if err != nil {
			return err
		}
		records = append(records, directoryMetadataRecord{
			Path: filepath.ToSlash(rel), Mode: uint32(info.Mode()), ModTimeUnixNano: info.ModTime().UnixNano(),
		})
		return nil
	})
	if err != nil {
		return nil, err
	}
	sort.Slice(records, func(i, j int) bool { return strings.ToLower(records[i].Path) < strings.ToLower(records[j].Path) })
	return records, nil
}

func equalDirectoryMetadata(a, b []directoryMetadataRecord) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if !strings.EqualFold(a[i].Path, b[i].Path) || a[i].Mode != b[i].Mode || a[i].ModTimeUnixNano != b[i].ModTimeUnixNano {
			return false
		}
	}
	return true
}

func fingerprintContentRecords(records []FileRecord) string {
	var b bytes.Buffer
	for _, r := range records {
		fmt.Fprintf(&b, "%s\x00%d\x00%s\n", strings.ToLower(filepath.ToSlash(r.Path)), r.Size, strings.ToUpper(r.SHA256))
	}
	return hashx.Bytes(b.Bytes())
}

func fingerprintMetadataRecords(files []FileRecord, dirs []directoryMetadataRecord) string {
	var b bytes.Buffer
	for _, d := range dirs {
		fmt.Fprintf(&b, "D\x00%s\x00%d\x00%d\n", strings.ToLower(filepath.ToSlash(d.Path)), d.Mode, d.ModTimeUnixNano)
	}
	for _, r := range files {
		fmt.Fprintf(&b, "F\x00%s\x00%d\x00%d\n", strings.ToLower(filepath.ToSlash(r.Path)), r.Mode, r.ModTimeUnixNano)
	}
	return hashx.Bytes(b.Bytes())
}

func CompareSnapshots(before, after SnapshotSet) (bool, []string) {
	problems := []string{}
	if len(before.Targets) != len(after.Targets) {
		return false, []string{"protected snapshot target count changed"}
	}
	beforeMap := map[string]TargetSnapshot{}
	for _, target := range before.Targets {
		beforeMap[strings.ToLower(target.ID)] = target
	}
	for _, target := range after.Targets {
		prior, ok := beforeMap[strings.ToLower(target.ID)]
		if !ok {
			problems = append(problems, "new protected target appeared: "+target.ID)
			continue
		}
		if !prior.Stable || !target.Stable {
			problems = append(problems, fmt.Sprintf("protected target %s was not captured stably before=%v after=%v", target.ID, prior.Stable, target.Stable))
		}
		if len(prior.Problems) > 0 || len(target.Problems) > 0 {
			problems = append(problems, fmt.Sprintf("protected target %s snapshot problem before=%v after=%v", target.ID, prior.Problems, target.Problems))
			continue
		}
		if prior.Exists != target.Exists || prior.Fingerprint != target.Fingerprint || prior.FileCount != target.FileCount || prior.TotalBytes != target.TotalBytes {
			problems = append(problems, "protected target content changed: "+target.ID)
		} else if prior.MetadataFingerprint != target.MetadataFingerprint || prior.RootMode != target.RootMode || prior.RootModTimeUnixNano != target.RootModTimeUnixNano {
			problems = append(problems, "protected target metadata changed: "+target.ID)
		}
	}
	sort.Strings(problems)
	return len(problems) == 0, problems
}
