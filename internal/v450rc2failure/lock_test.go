package v450rc2failure

import (
	"archive/zip"
	"encoding/json"
	"os"
	"path/filepath"
	"skyrimmodops/supervisor/internal/hashx"
	"testing"
)

func TestVerifySyntheticAcceptedFailure(t *testing.T) {
	root := t.TempDir()
	os.MkdirAll(filepath.Join(root, "config"), 0o755)
	os.MkdirAll(filepath.Join(root, "fixtures", "v450-rc2-failure"), 0o755)
	rel := "fixtures/v450-rc2-failure/evidence.zip"
	ep := filepath.Join(root, filepath.FromSlash(rel))
	f, _ := os.Create(ep)
	zw := zip.NewWriter(f)
	report := map[string]any{"version": "0.2.0-preview.4.5.0.rc.2", "passed": false, "qualification_mod_absent": true, "prospective_modlist_entry_absent": true, "modlist": map[string]any{"parse_problems": []string{"line 203 missing +/- prefix"}}, "loot_bridge": map[string]any{"passed": false, "lootcli": map[string]any{"path": ""}, "libloot": map[string]any{"path": ""}, "qt6core": map[string]any{"path": ""}}, "before_target": map[string]any{"passed": true}, "real_mo2_write_attempted": false, "formal_profile_write_attempted": false, "mod_activation_attempted": false, "cloud_calls_made": false}
	rb, _ := json.Marshal(report)
	files := map[string][]byte{"activation-target-preflight.json": rb, "activation-target-preflight.md": []byte("fail"), "loot-bridge-lock.json": []byte(`{"passed":false}`), "v440-final-parent.json": []byte(`{"passed":true}`)}
	mf := artifactManifest{}
	for n, b := range files {
		mf.Files = append(mf.Files, manifestEntry{Path: n, SHA256: hashx.Bytes(b), Size: int64(len(b))})
	}
	mb, _ := json.Marshal(mf)
	files["ARTIFACT-MANIFEST.json"] = mb
	for n, b := range files {
		w, _ := zw.Create(n)
		w.Write(b)
	}
	zw.Close()
	f.Close()
	info, _ := os.Stat(ep)
	eh, _ := hashx.FileStable(ep, 3)
	lock := Lock{SchemaVersion: "modops.v450-rc2-target-preflight-failure-regression-lock.v1", FailedCandidate: "0.2.0-preview.4.5.0.rc.2", Classification: "RC2_MODLIST_PREFIX_GRAMMAR_TOO_NARROW_FOR_OFFICIAL_MO2", Evidence: ArtifactLock{Filename: "evidence.zip", RelativePath: rel, SizeBytes: info.Size(), SHA256: eh.SHA256}, ExpectedReportMember: "activation-target-preflight.json", ExpectedReportSHA256: hashx.Bytes(rb), ExpectedParseProblems: []string{"line 203 missing +/- prefix"}, BeforeTargetPassed: true, QualificationModAbsent: true, ProspectiveModlistEntryAbsent: true, LootBridgeNotReached: true, RC2RerunProhibited: true}
	lb, _ := json.Marshal(lock)
	os.WriteFile(filepath.Join(root, "config", "v450-rc2-target-preflight-failure-lock.json"), lb, 0o644)
	got, err := Verify(root)
	if err != nil {
		t.Fatal(err)
	}
	if !got.Passed || !got.FailedBeforeLootBridge || !got.FailedBeforeMO2Write || got.ParseProblems != 1 {
		t.Fatalf("unexpected: %+v", got)
	}
}
