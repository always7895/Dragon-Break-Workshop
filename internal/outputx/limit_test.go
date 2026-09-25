package outputx

import (
	"fmt"
	"math"
	"path/filepath"
	"strings"
	"testing"
)

func assertInvalidZIPExpansionLimit(t *testing.T, path string, limit int64, audit Audit, err error) {
	t.Helper()
	if err == nil || err.Error() != "ZIP expansion limit must be positive" {
		t.Fatalf("nonpositive ZIP limit not rejected before audit: limit=%d passed=%t err=%v", limit, audit.Passed, err)
	}
	if audit.ZIPPath != path || audit.Passed || audit.SHA256 != "" || audit.Entries != 0 ||
		audit.TotalBytes != 0 || audit.FilesVerified != 0 || len(audit.Problems) != 0 {
		t.Fatalf("invalid limit produced archive-derived results: %+v", audit)
	}
}

func TestAuditZIPRejectsNonpositiveExpansionLimits(t *testing.T) {
	for _, reverse := range []bool{false, true} {
		// Reuse the unchanged safe fixture; only the scalar budget is invalid.
		// No large file, extraction or special filesystem node is required.
		path, _ := pathSetZIP(t, []string{"safe.txt"}, reverse)
		for _, tc := range []struct {
			name  string
			limit int64
		}{
			{"zero", 0},
			{"negative", -1},
			{"minimum", math.MinInt64},
			{"minimum_plus_one", math.MinInt64 + 1},
		} {
			t.Run(fmt.Sprintf("%s_reverse_%t", tc.name, reverse), func(t *testing.T) {
				audit, err := AuditZIP(path, tc.limit)
				assertInvalidZIPExpansionLimit(t, path, tc.limit, audit, err)
			})
		}
	}
}

func TestAuditZIPRejectsLimitBeforePathLookup(t *testing.T) {
	dir := t.TempDir()
	for _, tc := range []struct{ name, path string }{
		{"empty", ""},
		{"missing", filepath.Join(dir, "missing.zip")},
		{"directory", dir},
	} {
		for _, limit := range []int64{0, -1, math.MinInt64} {
			t.Run(fmt.Sprintf("%s_limit_%d", tc.name, limit), func(t *testing.T) {
				audit, err := AuditZIP(tc.path, limit)
				assertInvalidZIPExpansionLimit(t, tc.path, limit, audit, err)
			})
		}
	}
}

func TestAuditZIPPositiveExpansionLimitBoundaries(t *testing.T) {
	for _, reverse := range []bool{false, true} {
		path, total := pathSetZIP(t, []string{"safe.txt"}, reverse)
		if total <= 1 || total >= DefaultMaxBytes {
			t.Fatal("fixture does not exercise positive limit boundaries")
		}
		for _, tc := range []struct {
			name   string
			limit  int64
			passed bool
		}{
			{"one", 1, false},
			{"below_total", total - 1, false},
			{"exact_total", total, true},
			{"above_total", total + 1, true},
			{"default", DefaultMaxBytes, true},
			{"maximum", math.MaxInt64, true},
		} {
			t.Run(fmt.Sprintf("%s_reverse_%t", tc.name, reverse), func(t *testing.T) {
				audit, err := AuditZIP(path, tc.limit)
				if err != nil || audit.Passed != tc.passed || audit.TotalBytes > tc.limit {
					t.Fatalf("positive limit changed admission/accounting: limit=%d audit=%+v err=%v", tc.limit, audit, err)
				}
				if tc.passed {
					if audit.Entries != 2 || audit.FilesVerified != 1 || audit.TotalBytes != total || len(audit.Problems) != 0 {
						t.Fatalf("positive limit changed exact payload verification: %+v", audit)
					}
				} else if !strings.Contains(strings.Join(audit.Problems, "\n"), "ZIP expansion limit exceeded") {
					t.Fatalf("positive budget rejection was not caused by expansion limit: %+v", audit)
				}
			})
		}
	}
}
