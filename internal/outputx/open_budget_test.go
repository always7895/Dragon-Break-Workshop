package outputx

import (
	"archive/zip"
	"bytes"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"slices"
	"sort"
	"testing"
)

// Damage only the first local-header signature of an otherwise valid, small
// synthetic ZIP. Central metadata and compressed member bytes remain intact.
// The library opens the archive but returns a nil reader and ErrFormat when
// opening its first member. No extraction or transaction publication occurs.
func openFailureBudgetFixture(t *testing.T, method uint16, descriptor, reverse bool) (string, string, int64, int64) {
	t.Helper()
	payload := []byte("synthetic member-open budget payload\n")
	original, manifest := crcAuditFixture(t, payload, method, descriptor, reverse, nil)
	total := int64(len(payload) + len(manifest))
	baseline, err := AuditZIP(original, total)
	if err != nil || !baseline.Passed || baseline.Entries != 2 || baseline.FilesVerified != 1 || baseline.TotalBytes != total {
		t.Fatalf("undamaged fixture is not a valid exact-budget control: %+v err=%v", baseline, err)
	}
	info, err := os.Stat(original)
	if err != nil || info.Size() <= 0 || info.Size() > 4096 {
		t.Fatalf("fixture outside the small-archive bound: %v", err)
	}
	raw, err := os.ReadFile(original)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.HasPrefix(raw, []byte{'P', 'K', 3, 4}) {
		t.Fatal("fixture does not start with the expected local-header signature")
	}
	damaged := bytes.Clone(raw)
	damaged[0] = 'X'
	if damaged[0] == raw[0] || !bytes.Equal(damaged[1:], raw[1:]) {
		t.Fatal("fixture changed bytes beyond the first signature byte")
	}
	zr, err := zip.NewReader(bytes.NewReader(damaged), int64(len(damaged)))
	if err != nil {
		t.Fatalf("archive admission must succeed before member open fails: %v", err)
	}
	first, secondSize := ManifestName, int64(len(payload))
	second := "safe.bin"
	if reverse {
		first, second = second, first
		secondSize = int64(len(manifest))
	}
	if len(zr.File) != 2 || zr.File[0].Name != first || zr.File[1].Name != second ||
		zr.File[0].UncompressedSize64 != uint64(total-secondSize) || zr.File[1].UncompressedSize64 != uint64(secondSize) {
		t.Fatal("damaged fixture changed central names, order or declared sizes")
	}
	member, openErr := zr.File[0].Open()
	if member != nil {
		if err := member.Close(); err != nil {
			t.Fatal(err)
		}
	}
	if member != nil || !errors.Is(openErr, zip.ErrFormat) {
		t.Fatalf("fixture must fail before returning a member reader: reader=%v err=%v", member != nil, openErr)
	}
	path := filepath.Join(filepath.Dir(original), "bad-local-header.zip")
	if err := os.WriteFile(path, damaged, 0o600); err != nil {
		t.Fatal(err)
	}
	return path, first, total, secondSize
}

func TestAuditZIPOpenFailureKeepsBudget(t *testing.T) {
	for _, method := range []uint16{zip.Store, zip.Deflate} {
		for _, descriptor := range []bool{false, true} {
			for _, reverse := range []bool{false, true} {
				t.Run(fmt.Sprintf("method_%d_descriptor_%t_reverse_%t", method, descriptor, reverse), func(t *testing.T) {
					path, first, total, secondSize := openFailureBudgetFixture(t, method, descriptor, reverse)
					limit := total - 1
					if secondSize <= 0 || total-secondSize <= 0 || secondSize > limit || total-secondSize > limit {
						t.Fatal("fixture must isolate cumulative, not per-member, admission")
					}
					audit, err := AuditZIP(path, limit)
					if err != nil || audit.Passed || !slices.Contains(audit.Problems, first+": "+zip.ErrFormat.Error()) {
						t.Fatalf("member-open rejection premise changed: %+v err=%v", audit, err)
					}
					want := []string{first + ": " + zip.ErrFormat.Error(), "ZIP expansion limit exceeded", "artifact manifest missing from ZIP"}
					sort.Strings(want)
					if audit.Entries != 0 || audit.TotalBytes != 0 || audit.FilesVerified != 0 || !slices.Equal(audit.Problems, want) {
						t.Fatalf("failed member open refunded declared-byte budget: got=%+v want_problems=%q", audit, want)
					}
				})
			}
		}
	}
}

func TestAuditZIPOpenFailureExactBudgetControls(t *testing.T) {
	for _, method := range []uint16{zip.Store, zip.Deflate} {
		for _, descriptor := range []bool{false, true} {
			for _, reverse := range []bool{false, true} {
				t.Run(fmt.Sprintf("method_%d_descriptor_%t_reverse_%t", method, descriptor, reverse), func(t *testing.T) {
					path, first, total, secondSize := openFailureBudgetFixture(t, method, descriptor, reverse)
					audit, err := AuditZIP(path, total)
					want := []string{first + ": " + zip.ErrFormat.Error()}
					if reverse {
						want = append(want, "ZIP payload missing: safe.bin")
					} else {
						want = append(want, "artifact manifest missing from ZIP")
					}
					sort.Strings(want)
					if err != nil || audit.Passed || audit.Entries != 1 || audit.TotalBytes != secondSize || audit.FilesVerified != 0 || !slices.Equal(audit.Problems, want) {
						t.Fatalf("member-open failure changed exact-budget accounting: %+v err=%v want_problems=%q", audit, err, want)
					}
				})
			}
		}
	}
}
