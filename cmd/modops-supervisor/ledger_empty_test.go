package main

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"testing"

	"skyrimmodops/supervisor/internal/hashx"
)

func TestVerifyLedgerRejectsEmptyLedger(t *testing.T) {
	for _, tc := range []struct{ name, text string }{
		{"zero_bytes", ""},
		{"blank_lf", "\n\n"},
		{"blank_crlf", "\r\n\r\n"},
		{"ascii_whitespace", " \t \r\n\t \n"},
		{"unicode_whitespace", "\u2003\u00a0\r\n"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			root := t.TempDir()
			writePathLedger(t, root, tc.text)
			count, err := verifyLedger(root)
			if err == nil {
				t.Fatalf("empty ledger accepted without verifying any file: count=%d", count)
			}
			if count != 0 || err.Error() != "SHA256SUMS contains no entries" {
				t.Fatalf("empty ledger result: count=%d err=%v", count, err)
			}
		})
	}
}

func TestVerifyLedgerNonemptyLedgerControls(t *testing.T) {
	for _, emptyFile := range []bool{false, true} {
		for _, crlf := range []bool{false, true} {
			t.Run(fmt.Sprintf("empty_file_%t_crlf_%t", emptyFile, crlf), func(t *testing.T) {
				root := t.TempDir()
				payload := []byte("synthetic nonempty ledger control\n")
				if emptyFile {
					payload = nil
				}
				if err := os.WriteFile(filepath.Join(root, "safe.bin"), payload, 0o600); err != nil {
					t.Fatal(err)
				}
				newline := "\n"
				if crlf {
					newline = "\r\n"
				}
				// A ledger containing an entry for a zero-byte regular file is
				// valid; blank lines around that entry remain insignificant.
				writePathLedger(t, root, newline+" \t"+hashx.Bytes(payload)+"  safe.bin \t"+newline+newline)
				count, err := verifyLedger(root)
				if err != nil || count != 1 {
					t.Fatalf("nonempty ledger control changed: count=%d err=%v", count, err)
				}
			})
		}
	}
}

func TestVerifyLedgerEmptyCheckPreservesErrors(t *testing.T) {
	for _, name := range []string{"missing_ledger", "malformed", "valid_then_malformed"} {
		t.Run(name, func(t *testing.T) {
			root := t.TempDir()
			switch name {
			case "malformed":
				writePathLedger(t, root, "\n bad\n")
			case "valid_then_malformed":
				payload := []byte("synthetic diagnostic precedence control\n")
				if err := os.WriteFile(filepath.Join(root, "safe.bin"), payload, 0o600); err != nil {
					t.Fatal(err)
				}
				writePathLedger(t, root, hashx.Bytes(payload)+"  safe.bin\n\n bad\n")
			}
			count, err := verifyLedger(root)
			if count != 0 || err == nil {
				t.Fatalf("existing ledger error lost: count=%d err=%v", count, err)
			}
			if name == "missing_ledger" {
				var pathErr *os.PathError
				if !errors.Is(err, os.ErrNotExist) || !errors.As(err, &pathErr) {
					t.Fatalf("missing ledger lost filesystem error identity: %v", err)
				}
			} else if err.Error() != "invalid SHA256SUMS entry: bad" {
				t.Fatalf("malformed ledger error replaced by empty-ledger result: %v", err)
			}
		})
	}
}
