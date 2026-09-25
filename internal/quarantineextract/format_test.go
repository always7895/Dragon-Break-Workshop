package quarantineextract

import (
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/quarantineverify"
)

func TestValidateSealSHA256Format(t *testing.T) {
	for _, field := range []string{"artifact_key", "sha256"} {
		t.Run(field, func(t *testing.T) {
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
					entry := quarantineverify.Entry{
						CandidateID:  "format-probe",
						GameScopedID: 1,
						FileID:       2,
						ArtifactKey:  strings.Repeat("A", 64),
						SHA256:       strings.Repeat("B", 64),
						SizeBytes:    1,
					}
					if field == "artifact_key" {
						entry.ArtifactKey = tc.digest
					} else {
						entry.SHA256 = tc.digest
					}
					// Match the path to the key; do not let a path error mask a broken format guard.
					entry.FinalRelativePath = "quarantine/" + entry.ArtifactKey + ".archive"
					seal := quarantineverify.Seal{
						SchemaVersion:        quarantineverify.SchemaVersion,
						Provider:             "nexusmods",
						GameDomain:           "format-probe",
						Entries:              []quarantineverify.Entry{entry},
						QuarantineVerified:   true,
						FilesystemReadsMade:  true,
						PartFilesAbsent:      true,
						ArchiveMagicVerified: true,
					}
					err := validateSeal(seal)
					if tc.valid {
						if err != nil {
							t.Fatalf("valid representation rejected: %v", err)
						}
						return
					}
					const want = "Event105 archive seal contains an incomplete entry"
					if err == nil || err.Error() != want {
						t.Fatalf("got error %v; want digest-format entry error %q", err, want)
					}
				})
			}
		})
	}
}
