package outputx

import (
	"archive/zip"
	"bytes"
	"fmt"
	"io"
	"os"
	"slices"
	"sort"
	"testing"
)

// Reuse the unchanged CRC fixture and copy its compressed bytes verbatim.
// Only header flags change; these are mislabeled plaintext fixtures, not
// encrypted archives. No password, decryption, extraction or publication is used.
func flagAuditFixture(t *testing.T, payload []byte, method uint16, descriptor, reverse bool, addedFlags map[string]uint16) (string, []byte) {
	t.Helper()
	path, manifest := crcAuditFixture(t, payload, method, descriptor, reverse, nil)
	original, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	before, err := zip.NewReader(bytes.NewReader(original), int64(len(original)))
	if err != nil {
		t.Fatal(err)
	}
	var buffer bytes.Buffer
	zw := zip.NewWriter(&buffer)
	for _, f := range before.File {
		header := f.FileHeader
		header.Flags |= addedFlags[f.Name]
		w, err := zw.CreateRaw(&header)
		if err != nil {
			t.Fatal(err)
		}
		r, err := f.OpenRaw()
		if err != nil {
			t.Fatal(err)
		}
		if _, err := io.Copy(w, r); err != nil {
			t.Fatal(err)
		}
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	after, err := zip.NewReader(bytes.NewReader(buffer.Bytes()), int64(buffer.Len()))
	if err != nil {
		t.Fatal(err)
	}
	if len(after.File) != len(before.File) {
		t.Fatal("flag fixture changed the member count")
	}
	for i, f := range after.File {
		prior := before.File[i]
		if f.Name != prior.Name || f.Flags != prior.Flags|addedFlags[prior.Name] || f.Method != prior.Method ||
			f.Mode() != prior.Mode() || !f.Mode().IsRegular() || f.CRC32 != prior.CRC32 ||
			f.CompressedSize64 != prior.CompressedSize64 || f.UncompressedSize64 != prior.UncompressedSize64 {
			t.Fatal("flag fixture changed unrelated member metadata")
		}
		left, err := prior.OpenRaw()
		if err != nil {
			t.Fatal(err)
		}
		right, err := f.OpenRaw()
		if err != nil {
			t.Fatal(err)
		}
		leftBytes, leftErr := io.ReadAll(left)
		rightBytes, rightErr := io.ReadAll(right)
		if leftErr != nil || rightErr != nil || !bytes.Equal(leftBytes, rightBytes) {
			t.Fatal("flag fixture changed the compressed bytes")
		}
	}
	if err := os.WriteFile(path, buffer.Bytes(), 0o600); err != nil {
		t.Fatal(err)
	}
	return path, manifest
}

func TestAuditZIPRejectsEncryptionFlags(t *testing.T) {
	payload := []byte("synthetic unencrypted flag-admission payload\n")
	for _, flag := range []struct {
		name string
		bits uint16
	}{
		{"encrypted", 1 << 0},
		{"strong_only", 1 << 6},
		{"masked_only", 1 << 13},
		{"combined", 1<<0 | 1<<6 | 1<<13},
	} {
		for _, target := range []struct {
			name                 string
			manifestBad, fileBad bool
		}{
			{"manifest", true, false},
			{"payload", false, true},
			{"both", true, true},
		} {
			// Two bounded profiles, not a claim of every Cartesian combination.
			for _, profile := range []struct {
				name                string
				method              uint16
				descriptor, reverse bool
			}{
				{"stored", zip.Store, false, false},
				{"deflated_descriptor_reversed", zip.Deflate, true, true},
			} {
				t.Run(flag.name+"_"+target.name+"_"+profile.name, func(t *testing.T) {
					added := map[string]uint16{}
					var want []string
					wantEntries := 0
					var wantBytes int64
					if target.manifestBad {
						added[ManifestName] = flag.bits
						want = append(want, "encrypted ZIP entry is not supported: "+ManifestName, "artifact manifest missing from ZIP")
					}
					if target.fileBad {
						added["safe.bin"] = flag.bits
						want = append(want, "encrypted ZIP entry is not supported: safe.bin")
						if !target.manifestBad {
							want = append(want, "ZIP payload missing: safe.bin")
						}
					} else {
						wantEntries++
						wantBytes += int64(len(payload))
					}
					path, manifest := flagAuditFixture(t, payload, profile.method, profile.descriptor, profile.reverse, added)
					if !target.manifestBad {
						wantEntries++
						wantBytes += int64(len(manifest))
					}
					sort.Strings(want)
					audit, err := AuditZIP(path, 64*1024)
					if err != nil {
						t.Fatal(err)
					}
					if audit.Passed {
						t.Fatalf("encryption flags accepted as verified plaintext: flags=%#04x manifest=%t payload=%t", flag.bits, target.manifestBad, target.fileBad)
					}
					if audit.Entries != wantEntries || audit.TotalBytes != wantBytes || audit.FilesVerified != 0 || !slices.Equal(audit.Problems, want) {
						t.Fatalf("flagged member reached read accounting or wrong guard fired: %+v; want=%q", audit, want)
					}
				})
			}
		}
	}
}

func TestAuditZIPUnencryptedFlagControls(t *testing.T) {
	payload := []byte("synthetic unencrypted flag controls\n")
	for _, tc := range []struct {
		name       string
		method     uint16
		descriptor bool
		bits       uint16
		data       []byte
	}{
		{"stored", zip.Store, false, 0, payload},
		{"descriptor", zip.Deflate, true, 0, payload},
		{"utf8_stored", zip.Store, false, 1 << 11, payload},
		{"utf8_descriptor", zip.Deflate, true, 1 << 11, payload},
		{"deflate_maximum_hint", zip.Deflate, false, 1 << 1, payload},
		{"deflate_fast_hint", zip.Deflate, true, 1 << 2, payload},
		{"deflate_superfast_utf8", zip.Deflate, true, 1<<1 | 1<<2 | 1<<11, payload},
		{"empty", zip.Store, false, 0, nil},
		{"nonempty_zero_crc", zip.Deflate, true, 1 << 11, []byte{0x9d, 0x0a, 0xd9, 0x6d}},
	} {
		for _, reverse := range []bool{false, true} {
			t.Run(fmt.Sprintf("%s_reverse_%t", tc.name, reverse), func(t *testing.T) {
				path, manifest := flagAuditFixture(t, tc.data, tc.method, tc.descriptor, reverse, map[string]uint16{ManifestName: tc.bits, "safe.bin": tc.bits})
				audit, err := AuditZIP(path, 64*1024)
				if err != nil || !audit.Passed || audit.Entries != 2 || audit.FilesVerified != 1 ||
					audit.TotalBytes != int64(len(manifest)+len(tc.data)) || len(audit.Problems) != 0 {
					t.Fatalf("valid unencrypted ZIP flags rejected or accounting changed: %+v err=%v", audit, err)
				}
			})
		}
	}
}
