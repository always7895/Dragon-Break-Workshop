package outputx

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
)

type headerIdentityMember struct {
	name string
	data []byte
}

// Only fixture.zip is created on disk. Member names are retained as ZIP-header
// bytes, never used to create filesystem paths, extract or publish an artifact.
func headerIdentityZIP(t *testing.T, expected Entry, members []headerIdentityMember, manifestFirst bool) (string, int64) {
	t.Helper()
	manifest := Manifest{
		SchemaVersion: ManifestSchema, Product: buildinfo.Product, Version: buildinfo.Version,
		Kind: "HEADER_IDENTITY_TEST", GeneratedAt: time.Unix(0, 0).UTC(),
		Files: []Entry{expected},
	}
	manifestBytes, err := json.Marshal(manifest)
	if err != nil {
		t.Fatal(err)
	}
	manifestMember := headerIdentityMember{ManifestName, manifestBytes}
	entries := append([]headerIdentityMember(nil), members...)
	if manifestFirst {
		entries = append([]headerIdentityMember{manifestMember}, entries...)
	} else {
		entries = append(entries, manifestMember)
	}
	var buffer bytes.Buffer
	zw := zip.NewWriter(&buffer)
	for _, entry := range entries {
		header := &zip.FileHeader{Name: entry.name, Method: zip.Store}
		header.SetMode(0o600)
		w, err := zw.CreateHeader(header)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write(entry.data); err != nil {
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
	if len(zr.File) != len(entries) {
		t.Fatal("ZIP fixture lost entries")
	}
	for i, f := range zr.File {
		if f.Name != entries[i].name || !f.Mode().IsRegular() || f.UncompressedSize64 != uint64(len(entries[i].data)) {
			t.Fatal("ZIP fixture changed member-name bytes, mode or declared size")
		}
	}
	path := filepath.Join(t.TempDir(), "fixture.zip")
	if err := os.WriteFile(path, buffer.Bytes(), 0o600); err != nil {
		t.Fatal(err)
	}
	return path, int64(len(manifestBytes))
}

func TestAuditZIPRejectsBackslashHeaderAliases(t *testing.T) {
	for _, tc := range []struct{ name, raw, canonical string }{
		{"nested", `dir\safe.txt`, "dir/safe.txt"},
		{"deep", `one\two\safe.txt`, "one/two/safe.txt"},
		{"mixed_prefix", `one/two\safe.txt`, "one/two/safe.txt"},
		{"mixed_suffix", `one\two/safe.txt`, "one/two/safe.txt"},
		{"unicode", `資料\檔案.txt`, "資料/檔案.txt"},
	} {
		for _, first := range []bool{true, false} {
			t.Run(fmt.Sprintf("%s_manifest_first_%t", tc.name, first), func(t *testing.T) {
				wantGuard := fmt.Sprintf("portable path contains NUL or backslash: %q", tc.raw)
				if clean, err := filex.ValidatePortableRelative(tc.raw); clean != "" || err == nil || err.Error() != wantGuard {
					t.Fatalf("raw fixture did not violate portable-name policy: clean=%q err=%v", clean, err)
				}
				if clean, err := filex.ValidatePortableRelative(tc.canonical); err != nil || clean != tc.canonical {
					t.Fatalf("invalid canonical control: %q %v", clean, err)
				}
				if tc.raw == tc.canonical || strings.ReplaceAll(tc.raw, `\`, "/") != tc.canonical {
					t.Fatal("fixture did not expose the separator-normalization alias")
				}
				data := []byte("synthetic canonical payload\n")
				expected := Entry{Path: tc.canonical, SHA256: hashx.Bytes(data), Size: int64(len(data))}
				path, manifestSize := headerIdentityZIP(t, expected, []headerIdentityMember{{tc.raw, data}}, first)
				audit, err := AuditZIP(path, 64*1024)
				if err != nil {
					t.Fatal(err)
				}
				if audit.Passed {
					t.Fatalf("noncanonical ZIP header accepted as manifest identity: raw=%q manifest=%q", tc.raw, tc.canonical)
				}
				if audit.Entries != 1 || audit.FilesVerified != 0 || audit.TotalBytes != manifestSize || len(audit.Problems) != 2 ||
					audit.Problems[0] != "ZIP payload missing: "+tc.canonical || audit.Problems[1] != wantGuard {
					t.Fatalf("raw header reached canonical payload accounting or wrong guard fired: %+v", audit)
				}
			})
		}
	}
}

func TestAuditZIPRejectsBackslashBeforePayloadAccounting(t *testing.T) {
	for _, aliasFirst := range []bool{true, false} {
		t.Run(fmt.Sprintf("alias_first_%t", aliasFirst), func(t *testing.T) {
			canonical := headerIdentityMember{"dir/safe.txt", []byte("canonical payload\n")}
			alias := headerIdentityMember{`dir\safe.txt`, []byte("different unmanifested alias bytes\n")}
			members := []headerIdentityMember{canonical, alias}
			if aliasFirst {
				members = []headerIdentityMember{alias, canonical}
			}
			expected := Entry{Path: canonical.name, SHA256: hashx.Bytes(canonical.data), Size: int64(len(canonical.data))}
			path, manifestSize := headerIdentityZIP(t, expected, members, true)
			audit, err := AuditZIP(path, 64*1024)
			if err != nil {
				t.Fatal(err)
			}
			want := fmt.Sprintf("portable path contains NUL or backslash: %q", alias.name)
			if audit.Passed || audit.Entries != 2 || audit.FilesVerified != 1 || audit.TotalBytes != manifestSize+expected.Size ||
				len(audit.Problems) != 1 || audit.Problems[0] != want {
				t.Fatalf("backslash header influenced canonical payload accounting: %+v", audit)
			}
		})
	}
}

func TestAuditZIPHeaderIdentityControls(t *testing.T) {
	for _, tc := range []struct {
		name, manifest, header string
		passed                 bool
		problem                string
	}{
		{"root", "safe.txt", "safe.txt", true, ""},
		{"nested", "dir/safe.txt", "dir/safe.txt", true, ""},
		{"unicode", "資料/檔案.txt", "資料/檔案.txt", true, ""},
		{"nested_manifest_basename", "dir/" + ManifestName, "dir/" + ManifestName, true, ""},
		{"dot_component", "dir/safe.txt", "dir/./safe.txt", false, "portable path is not canonical relative form:"},
		{"double_slash", "dir/safe.txt", "dir//safe.txt", false, "portable path is not canonical relative form:"},
		{"manifest_backslash", `dir\safe.txt`, "dir/safe.txt", false, "portable path contains NUL or backslash:"},
		{"unmatched_manifest", "dir/other.txt", "dir/safe.txt", false, "ZIP payload missing: dir/other.txt"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			data := []byte("safe control payload\n")
			expected := Entry{Path: tc.manifest, SHA256: hashx.Bytes(data), Size: int64(len(data))}
			path, manifestSize := headerIdentityZIP(t, expected, []headerIdentityMember{{tc.header, data}}, true)
			audit, err := AuditZIP(path, 64*1024)
			if err != nil || audit.Passed != tc.passed {
				t.Fatalf("unexpected admission: %+v err=%v", audit, err)
			}
			if tc.passed {
				if audit.Entries != 2 || audit.FilesVerified != 1 || audit.TotalBytes != manifestSize+expected.Size || len(audit.Problems) != 0 {
					t.Fatalf("canonical identity/accounting changed: %+v", audit)
				}
			} else if !strings.Contains(strings.Join(audit.Problems, "\n"), tc.problem) {
				t.Fatalf("expected policy rejection %q missing: %+v", tc.problem, audit)
			}
		})
	}
}
