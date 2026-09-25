package outputx

import (
	"archive/zip"
	"bytes"
	"compress/flate"
	"encoding/json"
	"fmt"
	"hash/crc32"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"testing"
	"time"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/hashx"
)

// CreateRaw retains deliberately chosen CRC fields instead of repairing them.
// Only fixture.zip is materialized; no extraction or publication is performed.
func crcAuditFixture(t *testing.T, payload []byte, method uint16, descriptor, reverse bool, overrides map[string]uint32) (string, []byte) {
	t.Helper()
	manifest := Manifest{
		SchemaVersion: ManifestSchema, Product: buildinfo.Product, Version: buildinfo.Version,
		Kind: "CRC_TEST", GeneratedAt: time.Unix(0, 0).UTC(),
		Files: []Entry{{Path: "safe.bin", SHA256: hashx.Bytes(payload), Size: int64(len(payload))}},
	}
	manifestBytes, err := json.Marshal(manifest)
	if err != nil {
		t.Fatal(err)
	}
	contents := map[string][]byte{ManifestName: manifestBytes, "safe.bin": payload}
	ordered := []string{ManifestName, "safe.bin"}
	if reverse {
		slices.Reverse(ordered)
	}
	var flags uint16
	if descriptor {
		flags = 8
	}
	var buffer bytes.Buffer
	zw := zip.NewWriter(&buffer)
	for _, name := range ordered {
		data := contents[name]
		encoded := data
		if method == zip.Deflate {
			var compressed bytes.Buffer
			w, err := flate.NewWriter(&compressed, flate.DefaultCompression)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := w.Write(data); err != nil {
				t.Fatal(err)
			}
			if err := w.Close(); err != nil {
				t.Fatal(err)
			}
			encoded = compressed.Bytes()
		} else if method != zip.Store {
			t.Fatal("unsupported fixture method")
		}
		checksum := crc32.ChecksumIEEE(data)
		if declared, ok := overrides[name]; ok {
			checksum = declared
		}
		header := &zip.FileHeader{
			Name: name, Method: method, Flags: flags, CRC32: checksum,
			CompressedSize64: uint64(len(encoded)), UncompressedSize64: uint64(len(data)),
		}
		header.SetMode(0o600)
		w, err := zw.CreateRaw(header)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := w.Write(encoded); err != nil {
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
		name := ordered[i]
		wantCRC := crc32.ChecksumIEEE(contents[name])
		if declared, ok := overrides[name]; ok {
			wantCRC = declared
		}
		if f.Name != name || f.Method != method || f.Flags != flags || !f.Mode().IsRegular() ||
			f.UncompressedSize64 != uint64(len(contents[name])) || f.CRC32 != wantCRC {
			t.Fatal("ZIP fixture changed declared CRC, flags, name, mode or size")
		}
	}
	path := filepath.Join(t.TempDir(), "fixture.zip")
	if err := os.WriteFile(path, buffer.Bytes(), 0o600); err != nil {
		t.Fatal(err)
	}
	return path, manifestBytes
}

func TestAuditZIPRejectsOmittedZeroCRC(t *testing.T) {
	payload := []byte("synthetic nonzero-checksum payload\n")
	if crc32.ChecksumIEEE(payload) == 0 {
		t.Fatal("negative fixture must have a nonzero true payload CRC")
	}
	for _, tc := range []struct {
		name                 string
		manifestBad, fileBad bool
	}{
		{"manifest", true, false},
		{"payload", false, true},
		{"both", true, true},
	} {
		for _, method := range []uint16{zip.Store, zip.Deflate} {
			for _, reverse := range []bool{false, true} {
				t.Run(fmt.Sprintf("%s_method_%d_reverse_%t", tc.name, method, reverse), func(t *testing.T) {
					overrides := map[string]uint32{}
					var want []string
					wantEntries := 0
					var wantBytes int64
					if tc.manifestBad {
						overrides[ManifestName] = 0
						want = append(want, ManifestName+": CRC/read/size verification failed", "artifact manifest missing from ZIP")
					}
					if tc.fileBad {
						overrides["safe.bin"] = 0
						want = append(want, "safe.bin: CRC/read/size verification failed")
						if !tc.manifestBad {
							want = append(want, "ZIP payload missing: safe.bin")
						}
					} else {
						wantEntries++
						wantBytes += int64(len(payload))
					}
					path, manifest := crcAuditFixture(t, payload, method, false, reverse, overrides)
					if crc32.ChecksumIEEE(manifest) == 0 {
						t.Fatal("negative fixture must have a nonzero true manifest CRC")
					}
					if !tc.manifestBad {
						wantEntries++
						wantBytes += int64(len(manifest))
					}
					sort.Strings(want)
					audit, err := AuditZIP(path, 64*1024)
					if err != nil {
						t.Fatal(err)
					}
					if audit.Passed {
						t.Fatalf("incorrect zero CRC accepted despite nonzero content checksum: manifest_bad=%t payload_bad=%t", tc.manifestBad, tc.fileBad)
					}
					if audit.Entries != wantEntries || audit.TotalBytes != wantBytes || audit.FilesVerified != 0 || !slices.Equal(audit.Problems, want) {
						t.Fatalf("incorrect CRC reached successful-entry accounting or wrong guard fired: got=%+v want_problems=%q", audit, want)
					}
				})
			}
		}
	}
}

func TestAuditZIPCRCControls(t *testing.T) {
	payload := []byte("synthetic checksum controls\n")
	zeroPayload := []byte{0x9d, 0x0a, 0xd9, 0x6d}
	if crc32.ChecksumIEEE(zeroPayload) != 0 || crc32.ChecksumIEEE(payload) == 0 || crc32.ChecksumIEEE(payload) == 1 {
		t.Fatal("control fixture checksum premise is false")
	}
	for _, tc := range []struct {
		name       string
		data       []byte
		descriptor bool
		overrides  map[string]uint32
		passed     bool
	}{
		{"correct", payload, false, nil, true},
		{"descriptor_correct", payload, true, nil, true},
		{"empty_zero", nil, false, nil, true},
		{"nonempty_zero", zeroPayload, false, nil, true},
		{"wrong_nonzero", payload, false, map[string]uint32{"safe.bin": 1}, false},
		{"wrong_zero_descriptor", payload, true, map[string]uint32{"safe.bin": 0}, false},
	} {
		for _, method := range []uint16{zip.Store, zip.Deflate} {
			for _, reverse := range []bool{false, true} {
				t.Run(fmt.Sprintf("%s_method_%d_reverse_%t", tc.name, method, reverse), func(t *testing.T) {
					path, manifest := crcAuditFixture(t, tc.data, method, tc.descriptor, reverse, tc.overrides)
					audit, err := AuditZIP(path, 64*1024)
					if err != nil || audit.Passed != tc.passed {
						t.Fatalf("checksum policy control changed: %+v err=%v", audit, err)
					}
					if tc.passed {
						if audit.Entries != 2 || audit.FilesVerified != 1 || audit.TotalBytes != int64(len(manifest)+len(tc.data)) || len(audit.Problems) != 0 {
							t.Fatalf("valid CRC control accounting changed: %+v", audit)
						}
					} else {
						want := []string{"ZIP payload missing: safe.bin", "safe.bin: CRC/read/size verification failed"}
						if audit.Entries != 1 || audit.FilesVerified != 0 || audit.TotalBytes != int64(len(manifest)) || !slices.Equal(audit.Problems, want) {
							t.Fatalf("existing nonzero/descriptor CRC rejection changed: %+v", audit)
						}
					}
				})
			}
		}
	}
}
