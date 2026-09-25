package outputx

import (
	"archive/zip"
	"bytes"
	"fmt"
	"slices"
	"testing"
)

// Keep the fixture boundary independent of the production constant. Padding and
// the optional UTF-8 BOM count toward the same raw-byte limit as directory reads.
func paddedArtifactManifest(t *testing.T, size int, bom bool) []byte {
	t.Helper()
	if size < 4*1024*1024-1 || size > 4*1024*1024+1 {
		t.Fatal("manifest fixture size outside the bounded boundary window")
	}
	data := bytes.Repeat([]byte{' '}, size)
	offset := 0
	if bom {
		offset = copy(data, []byte{0xef, 0xbb, 0xbf})
	}
	manifest := artifactKeyManifest(t, "safe.txt")
	if copy(data[offset:], manifest) != len(manifest) {
		t.Fatal("manifest fixture truncated its JSON body")
	}
	return data
}

func TestAuditZIPRejectsOversizedManifest(t *testing.T) {
	const limit = 4 * 1024 * 1024
	for _, bom := range []bool{false, true} {
		t.Run(fmt.Sprintf("bom_%t", bom), func(t *testing.T) {
			raw := paddedArtifactManifest(t, limit+1, bom)
			root, path := artifactKeyFixture(t, raw, "safe.txt")
			wantDirectory := fmt.Sprintf("read artifact manifest: JSON document exceeds %d bytes", limit)
			if err := VerifyExtracted(root); err == nil || err.Error() != wantDirectory {
				t.Fatalf("existing directory size guard changed: %v", err)
			}
			// Preserve the earlier whole-archive budget diagnostic when both
			// declared limits are exceeded, without reading the manifest member.
			bounded, err := AuditZIP(path, limit)
			wantGlobal := []string{"ZIP expansion limit exceeded", "artifact manifest missing from ZIP"}
			if err != nil || bounded.Passed || bounded.Entries != 1 || bounded.FilesVerified != 0 ||
				bounded.TotalBytes != int64(len(artifactKeyPayload)) || !slices.Equal(bounded.Problems, wantGlobal) {
				t.Fatalf("global budget precedence changed: %+v err=%v", bounded, err)
			}
			audit, err := AuditZIP(path, 2*limit)
			if err != nil {
				t.Fatal(err)
			}
			if audit.Passed {
				t.Fatal("oversized manifest accepted only by ZIP despite directory byte-limit rejection")
			}
			want := []string{fmt.Sprintf("artifact manifest exceeds %d bytes", limit), "artifact manifest missing from ZIP"}
			if audit.Entries != 1 || audit.TotalBytes != int64(len(artifactKeyPayload)) || audit.FilesVerified != 0 || !slices.Equal(audit.Problems, want) {
				t.Fatalf("oversized manifest reached read accounting or wrong guard fired: %+v; want=%q", audit, want)
			}
		})
	}
}

func TestArtifactManifestSizeBoundaryControls(t *testing.T) {
	const limit = 4 * 1024 * 1024
	for _, size := range []int{limit - 1, limit} {
		for _, bom := range []bool{false, true} {
			t.Run(fmt.Sprintf("size_%d_bom_%t", size, bom), func(t *testing.T) {
				raw := paddedArtifactManifest(t, size, bom)
				root, path := artifactKeyFixture(t, raw, "safe.txt")
				if err := VerifyExtracted(root); err != nil {
					t.Fatalf("directory boundary control rejected: %v", err)
				}
				audit, err := AuditZIP(path, 2*limit)
				if err != nil || !audit.Passed || audit.Entries != 2 || audit.FilesVerified != 1 ||
					audit.TotalBytes != int64(size+len(artifactKeyPayload)) || len(audit.Problems) != 0 {
					t.Fatalf("ZIP boundary control rejected: %+v err=%v", audit, err)
				}
			})
		}
	}
}

func TestAuditZIPManifestBudgetDoesNotLimitPayload(t *testing.T) {
	const limit = 4 * 1024 * 1024
	payload := bytes.Repeat([]byte{'a'}, limit+1)
	path, manifest := crcAuditFixture(t, payload, zip.Deflate, true, false, nil)
	if len(manifest) >= limit {
		t.Fatal("large-payload control needs a small manifest")
	}
	audit, err := AuditZIP(path, 2*limit)
	if err != nil || !audit.Passed || audit.Entries != 2 || audit.FilesVerified != 1 ||
		audit.TotalBytes != int64(len(manifest)+len(payload)) || len(audit.Problems) != 0 {
		t.Fatalf("manifest byte budget incorrectly limited payload: %+v err=%v", audit, err)
	}
}
