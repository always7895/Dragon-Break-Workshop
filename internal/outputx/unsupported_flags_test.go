package outputx

import (
	"archive/zip"
	"fmt"
	"slices"
	"sort"
	"testing"
)

// Reuse the existing raw-copy fixture: the payload and compressed bytes do not
// change. These metadata fixtures do not implement the advertised extra formats.
func TestAuditZIPRejectsUnsupportedFlags(t *testing.T) {
	payload := []byte("synthetic unsupported-flag payload\n")
	for _, bits := range []uint16{
		0x0010, 0x0020, 0x0080, 0x0100, 0x0200,
		0x0400, 0x1000, 0x4000, 0x8000, 0xd7b0,
	} {
		for _, target := range []struct {
			name                 string
			manifestBad, fileBad bool
		}{
			{"manifest", true, false},
			{"payload", false, true},
			{"both", true, true},
		} {
			for _, profile := range []struct {
				name                string
				method              uint16
				descriptor, reverse bool
			}{
				{"stored", zip.Store, false, false},
				{"deflated_descriptor_reversed", zip.Deflate, true, true},
			} {
				t.Run(fmt.Sprintf("flags_%04x_%s_%s", bits, target.name, profile.name), func(t *testing.T) {
					added := map[string]uint16{}
					var want []string
					wantEntries := 0
					var wantBytes int64
					if target.manifestBad {
						added[ManifestName] = bits
						want = append(want, "unsupported ZIP entry flags: "+ManifestName, "artifact manifest missing from ZIP")
					}
					if target.fileBad {
						added["safe.bin"] = bits
						want = append(want, "unsupported ZIP entry flags: safe.bin")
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
						t.Fatalf("unsupported ZIP flags accepted as ordinary data: flags=%#04x target=%s profile=%s", bits, target.name, profile.name)
					}
					if audit.Entries != wantEntries || audit.TotalBytes != wantBytes || audit.FilesVerified != 0 || !slices.Equal(audit.Problems, want) {
						t.Fatalf("unsupported flags reached accounting or wrong guard fired: %+v; want=%q", audit, want)
					}
				})
			}
		}
	}
}

func TestAuditZIPKnownFlagMaskControls(t *testing.T) {
	payload := []byte("synthetic known-flag controls\n")
	// Preserve all combinations of the four admitted bits. Compression-option
	// bits on Store retain existing admission; no new format semantics are claimed.
	for _, bits := range []uint16{
		0x0000, 0x0002, 0x0004, 0x0006, 0x0008, 0x000a, 0x000c, 0x000e,
		0x0800, 0x0802, 0x0804, 0x0806, 0x0808, 0x080a, 0x080c, 0x080e,
	} {
		for _, method := range []uint16{zip.Store, zip.Deflate} {
			for _, reverse := range []bool{false, true} {
				t.Run(fmt.Sprintf("flags_%04x_method_%d_reverse_%t", bits, method, reverse), func(t *testing.T) {
					path, manifest := flagAuditFixture(t, payload, method, bits&8 != 0, reverse, map[string]uint16{ManifestName: bits, "safe.bin": bits})
					audit, err := AuditZIP(path, 64*1024)
					if err != nil || !audit.Passed || audit.Entries != 2 || audit.FilesVerified != 1 ||
						audit.TotalBytes != int64(len(manifest)+len(payload)) || len(audit.Problems) != 0 {
						t.Fatalf("known flag-mask combination changed: %+v err=%v", audit, err)
					}
				})
			}
		}
	}
}

func TestAuditZIPEncryptionFlagDiagnosticPrecedence(t *testing.T) {
	payload := []byte("synthetic mixed-flag control\n")
	for _, encrypted := range []uint16{0x0001, 0x0040, 0x2000, 0x2041} {
		t.Run(fmt.Sprintf("encryption_%04x", encrypted), func(t *testing.T) {
			bits := encrypted | 0xd7b0
			path, _ := flagAuditFixture(t, payload, zip.Deflate, true, true, map[string]uint16{ManifestName: bits, "safe.bin": bits})
			audit, err := AuditZIP(path, 64*1024)
			want := []string{
				"artifact manifest missing from ZIP",
				"encrypted ZIP entry is not supported: " + ManifestName,
				"encrypted ZIP entry is not supported: safe.bin",
			}
			if err != nil || audit.Passed || audit.Entries != 0 || audit.TotalBytes != 0 || audit.FilesVerified != 0 || !slices.Equal(audit.Problems, want) {
				t.Fatalf("existing encryption diagnostic precedence changed: %+v err=%v", audit, err)
			}
		})
	}
}
