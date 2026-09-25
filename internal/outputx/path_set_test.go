package outputx

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"strings"
	"testing"
	"time"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
)

// The contradictory paths exist only as ZIP names. The fixture creates a
// harmless fixture.zip, never extracts it or materializes its member paths.
func pathSetZIP(t *testing.T, names []string, reverse bool) (string, int64) {
	t.Helper()
	manifest := Manifest{
		SchemaVersion: ManifestSchema, Product: buildinfo.Product, Version: buildinfo.Version,
		Kind: "PATH_SET_TEST", GeneratedAt: time.Unix(0, 0).UTC(),
	}
	dataByName := make(map[string][]byte)
	var total int64
	for _, name := range names {
		if clean, err := filex.ValidatePortableRelative(name); err != nil || clean != name {
			t.Fatalf("fixture member must be individually canonical: %q %v", name, err)
		}
		if _, duplicate := dataByName[name]; duplicate || name == ManifestName {
			t.Fatalf("fixture must not replace an exact member name: %q", name)
		}
		data := []byte("synthetic path-set payload for " + name + "\n")
		dataByName[name] = data
		total += int64(len(data))
		manifest.Files = append(manifest.Files, Entry{Path: name, SHA256: hashx.Bytes(data), Size: int64(len(data))})
	}
	manifestBytes, err := json.Marshal(manifest)
	if err != nil {
		t.Fatal(err)
	}
	dataByName[ManifestName] = manifestBytes
	total += int64(len(manifestBytes))
	ordered := append([]string{ManifestName}, names...)
	if reverse {
		slices.Reverse(ordered)
	}
	var buffer bytes.Buffer
	zw := zip.NewWriter(&buffer)
	for _, name := range ordered {
		header := &zip.FileHeader{Name: name, Method: zip.Store}
		header.SetMode(0o600)
		w, err := zw.CreateHeader(header)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write(dataByName[name]); err != nil {
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	zr, err := zip.NewReader(bytes.NewReader(buffer.Bytes()), int64(buffer.Len()))
	if err != nil {
		t.Fatal(err)
	}
	if len(zr.File) != len(ordered) {
		t.Fatal("ZIP fixture lost entries")
	}
	for i, f := range zr.File {
		if f.Name != ordered[i] || !f.Mode().IsRegular() || f.UncompressedSize64 != uint64(len(dataByName[ordered[i]])) {
			t.Fatal("ZIP fixture changed name, order, mode or declared size")
		}
	}
	path := filepath.Join(t.TempDir(), "fixture.zip")
	if err := os.WriteFile(path, buffer.Bytes(), 0o600); err != nil {
		t.Fatal(err)
	}
	return path, total
}

func TestAuditZIPRejectsFileDirectoryConflicts(t *testing.T) {
	for _, tc := range []struct {
		name  string
		files []string
		pairs [][2]string
	}{
		{"direct", []string{"tree", "tree/leaf.txt"}, [][2]string{{"tree", "tree/leaf.txt"}}},
		{"non_immediate", []string{"a/b", "a/b/c/d.txt"}, [][2]string{{"a/b", "a/b/c/d.txt"}}},
		{"case_only", []string{"Tree", "tree/leaf.txt"}, [][2]string{{"Tree", "tree/leaf.txt"}}},
		{"unicode", []string{"資料", "資料/檔案.txt"}, [][2]string{{"資料", "資料/檔案.txt"}}},
		{"chain", []string{"a", "a/b", "a/b/c"}, [][2]string{{"a", "a/b"}, {"a", "a/b/c"}, {"a/b", "a/b/c"}}},
		{"two_branches", []string{"a", "a/x", "b", "b/y"}, [][2]string{{"a", "a/x"}, {"b", "b/y"}}},
		{"manifest_parent", []string{ManifestName + "/leaf.txt"}, [][2]string{{ManifestName, ManifestName + "/leaf.txt"}}},
		{"case_manifest_parent", []string{strings.ToLower(ManifestName) + "/leaf.txt"}, [][2]string{{ManifestName, strings.ToLower(ManifestName) + "/leaf.txt"}}},
	} {
		for _, reverse := range []bool{false, true} {
			t.Run(fmt.Sprintf("%s_reverse_%t", tc.name, reverse), func(t *testing.T) {
				var want []string
				for _, pair := range tc.pairs {
					// A slash boundary is required; a textual prefix alone is not
					// a file-as-directory conflict. Keep the existing fold policy.
					if !strings.HasPrefix(strings.ToLower(pair[1]), strings.ToLower(pair[0])+"/") {
						t.Fatal("fixture does not contain the declared ancestor conflict")
					}
					want = append(want, "ZIP file/directory path conflict: "+pair[0]+" and "+pair[1])
				}
				sort.Strings(want)
				path, total := pathSetZIP(t, tc.files, reverse)
				audit, err := AuditZIP(path, 64*1024)
				if err != nil {
					t.Fatal(err)
				}
				// This is a complete-set consistency check, not a new early-read
				// gate. All valid member bytes retain their original accounting.
				if audit.Entries != len(tc.files)+1 || audit.FilesVerified != len(tc.files) || audit.TotalBytes != total {
					t.Fatalf("unrelated read/hash/manifest guard or accounting changed: %+v", audit)
				}
				if audit.Passed {
					t.Fatalf("file/directory-conflicting ZIP accepted: members=%q", tc.files)
				}
				if !slices.Equal(audit.Problems, want) {
					t.Fatalf("wrong or nondeterministic conflicts: got %q want %q", audit.Problems, want)
				}
			})
		}
	}
}

func TestAuditZIPPathSetControls(t *testing.T) {
	for _, tc := range []struct {
		name  string
		files []string
	}{
		{"shared_directory", []string{"dir/a", "dir/b"}},
		{"prefix_boundary", []string{"tree", "treehouse/leaf"}},
		{"extension_boundary", []string{"file.txt", "file.txt.more/leaf"}},
		{"adjacent_file", []string{"dir/file", "dir/file-more/leaf"}},
		{"separate_nested", []string{"a/x/file", "a/y/file"}},
		{"unicode_shared", []string{"資料/甲", "資料/乙"}},
		{"nested_manifest_basename", []string{"dir/" + ManifestName}},
	} {
		for _, reverse := range []bool{false, true} {
			t.Run(fmt.Sprintf("%s_reverse_%t", tc.name, reverse), func(t *testing.T) {
				path, total := pathSetZIP(t, tc.files, reverse)
				audit, err := AuditZIP(path, 64*1024)
				if err != nil || !audit.Passed || len(audit.Problems) != 0 || audit.Entries != len(tc.files)+1 ||
					audit.FilesVerified != len(tc.files) || audit.TotalBytes != total {
					t.Fatalf("safe path set rejected or accounting changed: %+v err=%v", audit, err)
				}
			})
		}
	}
}
