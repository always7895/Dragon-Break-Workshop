package activation

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestPolicyBundled(t *testing.T) {
	p, err := LoadPolicy(filepath.Join("..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	if p.ModActivationAuthorized || p.CandidateSortAuthorized {
		t.Fatal("write/sort unexpectedly authorised")
	}
	if _, err := loadModlistFormatLock(filepath.Join("..", "..")); err != nil {
		t.Fatal(err)
	}
}

func writeModlist(t *testing.T, body string) string {
	t.Helper()
	p := filepath.Join(t.TempDir(), "modlist.txt")
	if err := os.WriteFile(p, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
	return p
}

func TestInspectModlistAcceptsOfficialMO2Prefixes(t *testing.T) {
	p := writeModlist(t, "# comment\r\n+Enabled MOD\r\n-Disabled MOD\r\n*Foreign DLC\r\n")
	s, err := inspectModlist(p, "unused")
	if err != nil {
		t.Fatal(err)
	}
	if s.EntryCount != 3 || s.EnabledCount != 1 || s.DisabledCount != 1 || s.ForeignCount != 1 || len(s.ParseProblems) != 0 || len(s.DuplicateNames) != 0 {
		t.Fatalf("unexpected stats: %+v", s)
	}
}

func TestInspectModlistRejectsUnknownPrefix(t *testing.T) {
	p := writeModlist(t, "?Unknown MOD\n")
	s, err := inspectModlist(p, "unused")
	if err != nil {
		t.Fatal(err)
	}
	if len(s.ParseProblems) != 1 || !strings.Contains(s.ParseProblems[0], "expected +, -, or *") {
		t.Fatalf("unexpected problems: %#v", s.ParseProblems)
	}
}

func TestInspectModlistDuplicateAcrossPrefixes(t *testing.T) {
	p := writeModlist(t, "+Same MOD\n*same mod\n")
	s, err := inspectModlist(p, "unused")
	if err != nil {
		t.Fatal(err)
	}
	if len(s.DuplicateNames) != 1 {
		t.Fatalf("duplicate not detected: %+v", s)
	}
}

func TestModlistMentionsAllOfficialPrefixes(t *testing.T) {
	for _, prefix := range []string{"+", "-", "*"} {
		p := writeModlist(t, prefix+"Candidate MOD\n")
		if !modlistMentions(p, "candidate mod") {
			t.Fatalf("prefix %q not recognized", prefix)
		}
	}
}
