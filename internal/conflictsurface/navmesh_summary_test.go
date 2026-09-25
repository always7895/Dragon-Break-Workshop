package conflictsurface

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"strings"
	"testing"
)

const navmeshDeletedCode = "deleted_navmesh_present"

// TestDeletedNavmeshRecordFlagsCannotBeHiddenBySummary verifies that the
// per-record Deleted/Navmesh flags cannot be reconciled away by the
// PluginSurface.DeletedNavmeshCount summary: any mismatch between the
// record-level flags and the summary must surface as a
// deleted_navmesh_present risk and blocked mod, and must make the
// conflict surface inadmissible.
func TestDeletedNavmeshRecordFlagsCannotBeHiddenBySummary(t *testing.T) {
	cases := []struct {
		name    string
		deleted bool
		navmesh bool
		summary int
		keys    int
		blocked bool
	}{
		{name: "no_flags_summary_zero", deleted: false, navmesh: false, summary: 0, keys: 1, blocked: false},
		{name: "deleted_only_summary_zero", deleted: true, navmesh: false, summary: 0, keys: 1, blocked: false},
		{name: "navmesh_only_summary_zero", deleted: false, navmesh: true, summary: 0, keys: 1, blocked: false},
		{name: "both_flags_summary_zero", deleted: true, navmesh: true, summary: 0, keys: 1, blocked: true},
		{name: "no_flags_summary_one", deleted: false, navmesh: false, summary: 1, keys: 1, blocked: true},
		{name: "both_flags_summary_one", deleted: true, navmesh: true, summary: 1, keys: 1, blocked: true},
		{name: "two_keys_both_flags_summary_zero", deleted: true, navmesh: true, summary: 0, keys: 2, blocked: true},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			raws := navmeshFixture(t)

			records := make([]PluginRecord, 0, tc.keys)
			for i := 0; i < tc.keys; i++ {
				key := "navm:00012345"
				if i == 1 {
					key = "navm:00012346"
				}
				records = append(records, PluginRecord{
					Key:          key,
					RecordSHA256: strings.Repeat("a", 64),
					Deleted:      tc.deleted,
					Navmesh:      tc.navmesh,
				})
			}

			input := InputDocument{
				SchemaVersion:    InputSchemaVersion,
				ArchiveManifests: []ArchiveManifest{},
				PluginSurfaces: []PluginSurface{{
					ModID:               "mod-fomod",
					PluginTarget:        "test.esp",
					PluginContentSHA256: strings.Repeat("d", 64),
					ReviewSHA256:        strings.Repeat("e", 64),
					DeletedNavmeshCount: tc.summary,
					Records:             records,
				}},
			}
			inputRaw := navmeshJSON(t, input)

			rawsBefore := [5][]byte{}
			for i := range raws {
				rawsBefore[i] = append([]byte(nil), raws[i]...)
			}
			inputRawBefore := append([]byte(nil), inputRaw...)

			out, err := BuildFromRaw(raws[0], raws[1], raws[2], raws[3], raws[4], inputRaw)
			if err != nil {
				t.Fatalf("BuildFromRaw: %v", err)
			}

			if got := out.ConflictSurfaceAdmissible; got != !tc.blocked {
				t.Errorf("ConflictSurfaceAdmissible = %v, want %v", got, !tc.blocked)
			}

			wantSignals := 0
			if tc.blocked {
				wantSignals = 1
			}

			riskHits := 0
			for _, r := range out.Risks {
				if r.Code == navmeshDeletedCode {
					riskHits++
				}
			}
			if riskHits != wantSignals {
				t.Errorf("filtered %s risks = %d, want %d", navmeshDeletedCode, riskHits, wantSignals)
			}

			blockedHits := 0
			for _, b := range out.BlockedMods {
				for _, code := range b.Codes {
					if code == navmeshDeletedCode {
						blockedHits++
						break
					}
				}
			}
			if blockedHits != wantSignals {
				t.Errorf("filtered %s blocked mods = %d, want %d", navmeshDeletedCode, blockedHits, wantSignals)
			}

			if got, want := out.Counts.PluginRecords, len(input.PluginSurfaces[0].Records); got != want {
				t.Errorf("Counts.PluginRecords = %d, want %d (record length)", got, want)
			}

			sum := sha256.Sum256(inputRaw)
			if want := hex.EncodeToString(sum[:]); out.InputDocumentSHA256 != want {
				t.Errorf("InputDocumentSHA256 = %s, want %s (bound to raw input bytes)", out.InputDocumentSHA256, want)
			}

			for i := range raws {
				if !bytes.Equal(rawsBefore[i], raws[i]) {
					t.Errorf("raws[%d] mutated by BuildFromRaw", i)
				}
			}
			if !bytes.Equal(inputRawBefore, inputRaw) {
				t.Error("input raw mutated by BuildFromRaw")
			}
		})
	}
}
