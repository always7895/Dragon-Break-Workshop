package regression

import (
	"archive/zip"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"

	"skyrimmodops/supervisor/internal/hashx"
)

func TestVerifyRC19WindowsAcceptance(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "fixtures", "rc19")
	_ = os.MkdirAll(dir, 0o755)
	files := map[string][]byte{"game-paths.json": []byte(`{"x":1}`)}
	manifest := map[string]any{"files": []map[string]any{{"path": "game-paths.json", "size": len(files["game-paths.json"]), "sha256": hashx.Bytes(files["game-paths.json"])}}}
	mb, _ := json.Marshal(manifest)
	files["ARTIFACT-MANIFEST.json"] = mb
	zipPath := filepath.Join(dir, "d.zip")
	zf, _ := os.Create(zipPath)
	zw := zip.NewWriter(zf)
	for n, b := range files {
		w, _ := zw.Create(n)
		_, _ = w.Write(b)
	}
	_ = zw.Close()
	_ = zf.Close()
	info, _ := os.Stat(zipPath)
	h, _ := hashx.File(zipPath)
	decisionPath := filepath.Join(dir, "gates.zip")
	df, _ := os.Create(decisionPath)
	dw := zip.NewWriter(df)
	for _, name := range []string{"RC19-Windows-Acceptance-RC20-Gates.md", "RC19-Windows-Acceptance-RC20-Gates.json", "SHA256SUMS.txt"} {
		w, _ := dw.Create(name)
		_, _ = w.Write([]byte(name))
	}
	_ = dw.Close()
	_ = df.Close()
	decisionInfo, _ := os.Stat(decisionPath)
	decisionHash, _ := hashx.File(decisionPath)
	lock := map[string]any{"schema_version": "modops.rc19-windows-acceptance-lock.v1", "discovery_artifact": map[string]any{"filename": "d.zip", "size": info.Size(), "sha256": h, "artifact_manifest_files": 1}, "acceptance_decision_artifact": map[string]any{"filename": "gates.zip", "size": decisionInfo.Size(), "sha256": decisionHash}, "self_validation_artifact": map[string]any{"filename": "s.zip", "size": 1, "sha256": "AA", "bundled": false, "status": "PASS_BY_EXECUTOR_REPORT_PENDING_ATTACHMENT_RECHECK"}, "formal_release_deferred_to": "0.2.0-preview.4.3.0.rc.20", "formal_release_allowed": false}
	lb, _ := json.Marshal(lock)
	_ = os.WriteFile(filepath.Join(dir, "windows-acceptance-lock.json"), lb, 0o644)
	if err := VerifyRC19WindowsAcceptance(root); err != nil {
		t.Fatal(err)
	}
}
