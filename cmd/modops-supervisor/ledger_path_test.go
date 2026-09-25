package main

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/hashx"
)

// The package and its sibling fixture are both inside the same owned TempDir.
// Tests call only verifyLedger, never cmdSelfTest or discovery/runtime commands.
func ledgerPathFixture(t *testing.T) (string, string) {
	t.Helper()
	base := t.TempDir()
	root := filepath.Join(base, "package")
	if err := os.MkdirAll(filepath.Join(root, "sub"), 0o700); err != nil {
		t.Fatal(err)
	}
	payload := []byte("synthetic checksum path fixture\n")
	for _, rel := range []string{"outside.bin", "package/safe.bin", "package/sub/nested.bin", "package/space name.txt", "package/資料.bin"} {
		if err := os.WriteFile(filepath.Join(base, filepath.FromSlash(rel)), payload, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	return root, hashx.Bytes(payload)
}

func writePathLedger(t *testing.T, root, text string) {
	t.Helper()
	if err := os.WriteFile(filepath.Join(root, "SHA256SUMS.txt"), []byte(text), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestVerifyLedgerRejectsNoncanonicalPaths(t *testing.T) {
	for _, tc := range []struct{ name, path string }{
		{"parent", "../outside.bin"},
		{"nested_parent", "sub/../../outside.bin"},
		{"reentered_parent", "../package/../outside.bin"},
		{"dot_alias", "./safe.bin"},
		{"parent_alias", "sub/../safe.bin"},
		{"repeated_separator", "sub//nested.bin"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			root, digest := ledgerPathFixture(t)
			writePathLedger(t, root, digest+"  "+tc.path+"\n")
			count, err := verifyLedger(root)
			if err == nil {
				t.Fatalf("noncanonical ledger target accepted: path=%q count=%d", tc.path, count)
			}
			want := fmt.Sprintf("unsafe SHA256SUMS path: %s: portable path is not canonical relative form: %q", tc.path, tc.path)
			if count != 0 || err.Error() != want {
				t.Fatalf("noncanonical path not rejected by the pre-hash guard: count=%d err=%v want=%q", count, err, want)
			}
		})
	}
}

func TestVerifyLedgerPortableControls(t *testing.T) {
	for _, rel := range []string{"safe.bin", "sub/nested.bin", "space name.txt", "資料.bin"} {
		for _, crlf := range []bool{false, true} {
			t.Run(fmt.Sprintf("%s_crlf_%t", rel, crlf), func(t *testing.T) {
				root, digest := ledgerPathFixture(t)
				newline := "\n"
				if crlf {
					newline = "\r\n"
					digest = strings.ToUpper(digest)
				}
				// Preserve accepted blank lines, outer whitespace, hash case,
				// canonical nesting and spaces inside a filename.
				writePathLedger(t, root, newline+" \t"+digest+"  "+rel+" \t"+newline+newline)
				count, err := verifyLedger(root)
				if err != nil || count != 1 {
					t.Fatalf("portable ledger control changed: count=%d err=%v", count, err)
				}
			})
		}
	}
}

func TestVerifyLedgerExistingFailures(t *testing.T) {
	for _, name := range []string{"malformed", "duplicate", "case_duplicate", "self", "digest_mismatch"} {
		t.Run(name, func(t *testing.T) {
			root, digest := ledgerPathFixture(t)
			line := digest + "  safe.bin\n"
			var text, want string
			switch name {
			case "malformed":
				text, want = "bad\n", "invalid SHA256SUMS entry: bad"
			case "duplicate":
				text, want = line+line, "invalid/duplicate SHA256SUMS path: safe.bin"
			case "case_duplicate":
				text, want = line+digest+"  SAFE.BIN\n", "invalid/duplicate SHA256SUMS path: SAFE.BIN"
			case "self":
				text, want = digest+"  SHA256SUMS.txt\n", "invalid/duplicate SHA256SUMS path: SHA256SUMS.txt"
			case "digest_mismatch":
				wrong := strings.Repeat("0", 64)
				if digest == wrong {
					t.Fatal("wrong-digest premise is false")
				}
				text, want = wrong+"  safe.bin\n", "SHA256SUMS mismatch: safe.bin"
			}
			writePathLedger(t, root, text)
			count, err := verifyLedger(root)
			if count != 0 || err == nil || err.Error() != want {
				t.Fatalf("existing ledger rejection changed: count=%d err=%v want=%q", count, err, want)
			}
		})
	}
}
