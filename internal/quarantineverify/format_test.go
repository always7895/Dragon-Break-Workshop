package quarantineverify

import (
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/downloadplan"
	"skyrimmodops/supervisor/internal/quarantinedownload"
)

func TestValidateEntryIdentitySHA256Format(t *testing.T) {
	planned := downloadplan.Entry{
		CandidateID:       "format-probe",
		GameScopedID:      1,
		FileID:            2,
		ArtifactKey:       strings.Repeat("A", 64),
		FinalRelativePath: "quarantine/" + strings.Repeat("A", 64) + ".archive",
	}
	for _, tc := range []struct {
		name, digest string
		valid        bool
	}{
		{"upper", strings.Repeat("ABCDEF0123456789", 4), true},
		{"zeros", strings.Repeat("0", 64), true},
		{"empty", "", false},
		{"short", strings.Repeat("A", 63), false},
		{"long", strings.Repeat("A", 65), false},
		{"lower", strings.Repeat("a", 64), false},
		{"non_hex", strings.Repeat("A", 63) + "G", false},
		{"space", strings.Repeat("A", 63) + " ", false},
		{"newline", strings.Repeat("A", 63) + "\n", false},
		{"nul", strings.Repeat("A", 63) + "\x00", false},
		{"replacement", strings.Repeat("A", 61) + "\ufffd", false},
		{"invalid_utf8", strings.Repeat("A", 63) + "\xff", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			downloaded := quarantinedownload.Entry{
				CandidateID:       planned.CandidateID,
				GameScopedID:      planned.GameScopedID,
				FileID:            planned.FileID,
				ArtifactKey:       planned.ArtifactKey,
				FinalRelativePath: planned.FinalRelativePath,
				SHA256:            tc.digest,
			}
			// Keep identity fields equal so a failure must exercise the digest guard.
			err := validateEntryIdentity(planned, downloaded)
			if tc.valid {
				if err != nil {
					t.Fatalf("valid representation rejected: %v", err)
				}
				return
			}
			const want = `quarantine archive identity mismatch: candidate "format-probe" has invalid SHA-256`
			if !errors.Is(err, ErrArchiveIdentityMismatch) || err.Error() != want {
				t.Fatalf("got error %v; want digest-format identity error %q", err, want)
			}
		})
	}
}
