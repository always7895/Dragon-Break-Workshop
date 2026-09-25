package outputx

import (
	"archive/zip"
	"fmt"
	"hash/crc32"
	"slices"
	"sort"
	"testing"
)

func TestAuditZIPFailedReadsDoNotRefundBudget(t *testing.T) {
	payload := []byte("synthetic failed-read budget payload\n")
	for _, method := range []uint16{zip.Store, zip.Deflate} {
		for _, descriptor := range []bool{false, true} {
			for _, reverse := range []bool{false, true} {
				for _, badCRC := range []uint32{0, 1} {
					t.Run(fmt.Sprintf("method_%d_descriptor_%t_reverse_%t_crc_%d", method, descriptor, reverse, badCRC), func(t *testing.T) {
						first := ManifestName
						if reverse {
							first = "safe.bin"
						}
						path, manifest := crcAuditFixture(t, payload, method, descriptor, reverse, map[string]uint32{first: badCRC})
						if crc32.ChecksumIEEE(payload) == badCRC || crc32.ChecksumIEEE(manifest) == badCRC {
							t.Fatal("negative fixture CRC premise is false")
						}
						// Each member fits individually; together their truthful sizes
						// exceed the limit by one byte. A failed first read must still
						// reserve its declared size, not admit the second member.
						limit := int64(len(payload) + len(manifest) - 1)
						if int64(len(payload)) > limit || int64(len(manifest)) > limit {
							t.Fatal("fixture does not isolate cumulative admission")
						}
						audit, err := AuditZIP(path, limit)
						if err != nil || audit.Passed || !slices.Contains(audit.Problems, first+": CRC/read/size verification failed") {
							t.Fatalf("CRC failure premise changed: %+v err=%v", audit, err)
						}
						want := []string{first + ": CRC/read/size verification failed", "ZIP expansion limit exceeded", "artifact manifest missing from ZIP"}
						sort.Strings(want)
						if audit.Entries != 0 || audit.TotalBytes != 0 || audit.FilesVerified != 0 || !slices.Equal(audit.Problems, want) {
							t.Fatalf("failed member refunded declared-byte budget: got=%+v want_problems=%q", audit, want)
						}
					})
				}
			}
		}
	}
}

func TestAuditZIPFailedReadBudgetControls(t *testing.T) {
	payload := []byte("synthetic exact-budget controls\n")
	for _, method := range []uint16{zip.Store, zip.Deflate} {
		for _, descriptor := range []bool{false, true} {
			for _, reverse := range []bool{false, true} {
				for _, bad := range []bool{false, true} {
					t.Run(fmt.Sprintf("method_%d_descriptor_%t_reverse_%t_bad_%t", method, descriptor, reverse, bad), func(t *testing.T) {
						first := ManifestName
						if reverse {
							first = "safe.bin"
						}
						overrides := map[string]uint32{}
						if bad {
							overrides[first] = 0
						}
						path, manifest := crcAuditFixture(t, payload, method, descriptor, reverse, overrides)
						if crc32.ChecksumIEEE(payload) == 0 || crc32.ChecksumIEEE(manifest) == 0 {
							t.Fatal("control fixture CRC premise is false")
						}
						total := int64(len(payload) + len(manifest))
						audit, err := AuditZIP(path, total)
						wantEntries, wantVerified, wantBytes := 2, 1, total
						var want []string
						if bad {
							wantEntries, wantVerified = 1, 0
							want = append(want, first+": CRC/read/size verification failed")
							if reverse {
								wantBytes = int64(len(manifest))
								want = append(want, "ZIP payload missing: safe.bin")
							} else {
								wantBytes = int64(len(payload))
								want = append(want, "artifact manifest missing from ZIP")
							}
						}
						sort.Strings(want)
						if err != nil || audit.Passed != !bad || audit.Entries != wantEntries || audit.FilesVerified != wantVerified ||
							audit.TotalBytes != wantBytes || !slices.Equal(audit.Problems, want) {
							t.Fatalf("exact-budget verified accounting changed: %+v err=%v want_problems=%q", audit, err, want)
						}
					})
				}
			}
		}
	}
}
