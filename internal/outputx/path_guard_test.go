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
	"skyrimmodops/supervisor/internal/hashx"
)

// Only the harmless fixture.zip path is created. Member names remain bytes in
// ZIP headers; no extraction, transaction publication or device open is used.
func portableAuditFixture(t *testing.T, member string, extras ...string) (string, int64) {
	t.Helper()
	payload := []byte("synthetic path-admission payload\n")
	manifest := Manifest{
		SchemaVersion: ManifestSchema, Product: buildinfo.Product, Version: buildinfo.Version,
		Kind: "PORTABLE_PATH_TEST", GeneratedAt: time.Unix(0, 0).UTC(),
		Files: []Entry{{Path: member, SHA256: hashx.Bytes(payload), Size: int64(len(payload))}},
	}
	manifestBytes, err := json.Marshal(manifest)
	if err != nil {
		t.Fatal(err)
	}
	var buffer bytes.Buffer
	zw := zip.NewWriter(&buffer)
	names := append([]string{ManifestName, member}, extras...)
	for i, name := range names {
		header := &zip.FileHeader{Name: name, Method: zip.Store, NonUTF8: true}
		header.SetMode(0o600)
		w, err := zw.CreateHeader(header)
		if err != nil {
			t.Fatal(err)
		}
		data := payload
		if i == 0 {
			data = manifestBytes
		}
		if _, err := w.Write(data); err != nil {
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	zr, err := zip.NewReader(bytes.NewReader(buffer.Bytes()), int64(buffer.Len()))
	if err != nil || len(zr.File) != len(names) {
		t.Fatalf("bad ZIP fixture: %v", err)
	}
	for i, entry := range zr.File {
		if entry.Name != names[i] {
			t.Fatal("ZIP fixture did not preserve exact member-name bytes")
		}
	}
	path := filepath.Join(t.TempDir(), "fixture.zip")
	if err := os.WriteFile(path, buffer.Bytes(), 0o600); err != nil {
		t.Fatal(err)
	}
	return path, int64(len(manifestBytes))
}

func TestAuditZIPRejectsPortableDeviceAliases(t *testing.T) {
	for _, tc := range []struct{ name, member, component string }{
		{"console", "CONIN$", "CONIN$"},
		{"superscript", "COM¹.bin", "COM¹.bin"},
		{"ancestor", "dir/LPT²/file.txt", "LPT²"},
		{"space_before_extension", "CON .bin", "CON .bin"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			path, manifestSize := portableAuditFixture(t, tc.member)
			audit, err := AuditZIP(path, 64*1024)
			if err != nil {
				t.Fatal(err)
			}
			if audit.Passed {
				t.Fatalf("ZIP with portable device alias accepted: %q", tc.member)
			}
			want := fmt.Sprintf("portable path uses a Windows-reserved name: %q", tc.component)
			// Both header admission and manifest-path admission must reject it.
			if len(audit.Problems) != 2 || audit.Problems[0] != want || audit.Problems[1] != want || audit.Entries != 1 || audit.FilesVerified != 0 || audit.TotalBytes != manifestSize {
				t.Fatalf("unsafe payload reached read/verification accounting or wrong guard fired: %+v", audit)
			}
		})
	}
}

func TestAuditZIPRejectsInvalidUnicodeHeadersBeforeRead(t *testing.T) {
	path, _ := portableAuditFixture(t, "safe.txt", "bad\xff.bin", "bad\ufffd.bin")
	audit, err := AuditZIP(path, 64*1024)
	if err != nil {
		t.Fatal(err)
	}
	problems := strings.Join(audit.Problems, "\n")
	if audit.Passed || audit.Entries != 2 || audit.FilesVerified != 1 || len(audit.Problems) != 2 ||
		!strings.Contains(problems, "portable path is not valid UTF-8") ||
		!strings.Contains(problems, "portable path contains Unicode replacement character U+FFFD") {
		t.Fatalf("invalid headers were not rejected before payload accounting: %+v", audit)
	}
}

func TestAuditZIPKeepsSafePortableNames(t *testing.T) {
	for _, member := range []string{"dir/safe.txt", "dir/COM10 .bin"} {
		t.Run(member, func(t *testing.T) {
			path, _ := portableAuditFixture(t, member)
			audit, err := AuditZIP(path, 64*1024)
			if err != nil || !audit.Passed || audit.Entries != 2 || audit.FilesVerified != 1 {
				t.Fatalf("safe ZIP rejected: %+v err=%v", audit, err)
			}
		})
	}
}
