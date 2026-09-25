package outputx

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const artifactKeyPayload = "synthetic artifact manifest payload\n"

func artifactKeyManifest(t *testing.T, names ...string) []byte {
	t.Helper()
	manifest := Manifest{
		SchemaVersion: ManifestSchema, Product: buildinfo.Product, Version: buildinfo.Version,
		Kind: "MANIFEST_KEYS_TEST", GeneratedAt: time.Unix(0, 0).UTC(),
	}
	for _, name := range names {
		manifest.Files = append(manifest.Files, Entry{Path: name, SHA256: hashx.String(artifactKeyPayload), Size: int64(len(artifactKeyPayload))})
	}
	data, err := json.Marshal(manifest)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

// Build a synthetic directory directly and reuse the unchanged ZIP writer.
// No archive extraction, transaction publication or runtime path is used.
func artifactKeyFixture(t *testing.T, manifest []byte, names ...string) (string, string) {
	t.Helper()
	parent := t.TempDir()
	root := filepath.Join(parent, "artifact")
	if err := os.Mkdir(root, 0o700); err != nil {
		t.Fatal(err)
	}
	for _, name := range names {
		if name != "safe.txt" && name != "other.txt" {
			t.Fatal("fixture only permits fixed harmless payload names")
		}
		if err := os.WriteFile(filepath.Join(root, name), []byte(artifactKeyPayload), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(root, ManifestName), manifest, 0o600); err != nil {
		t.Fatal(err)
	}
	zipPath := filepath.Join(parent, "fixture.zip")
	if err := writeDeterministicZIP(root, zipPath); err != nil {
		t.Fatal(err)
	}
	zr, err := zip.OpenReader(zipPath)
	if err != nil {
		t.Fatal(err)
	}
	defer zr.Close()
	if len(zr.File) != len(names)+1 {
		t.Fatal("fixture entry count changed")
	}
	manifestCount := 0
	for _, f := range zr.File {
		if !f.Mode().IsRegular() {
			t.Fatal("fixture entry is not regular")
		}
		if f.Name != ManifestName {
			if !slices.Contains(names, f.Name) {
				t.Fatal("fixture introduced an unexpected payload")
			}
			continue
		}
		manifestCount++
		r, err := f.Open()
		if err != nil {
			t.Fatal(err)
		}
		data, readErr := io.ReadAll(r)
		closeErr := r.Close()
		if readErr != nil || closeErr != nil || !bytes.Equal(data, manifest) {
			t.Fatalf("ZIP writer changed raw manifest bytes: read=%v close=%v", readErr, closeErr)
		}
	}
	if manifestCount != 1 {
		t.Fatal("fixture lost or duplicated the manifest member")
	}
	return root, zipPath
}

func TestArtifactManifestRejectsAmbiguousKeys(t *testing.T) {
	base := artifactKeyManifest(t, "safe.txt")
	for _, tc := range []struct {
		name, key, spelling, decodedFirst, firstValue, location string
	}{
		{"schema", "schema_version", `"schema_version"`, "schema_version", `"OTHER"`, "$"},
		{"product", "product", `"product"`, "product", `"OTHER"`, "$"},
		{"version", "version", `"version"`, "version", `"0"`, "$"},
		{"kind", "kind", `"kind"`, "kind", `""`, "$"},
		{"timestamp", "generated_at", `"generated_at"`, "generated_at", `"2000-01-01T00:00:00Z"`, "$"},
		{"files", "files", `"files"`, "files", `[]`, "$"},
		{"path", "path", `"path"`, "path", `"missing.txt"`, "$.files[0]"},
		{"digest", "sha256", `"sha256"`, "sha256", `""`, "$.files[0]"},
		{"size", "size", `"size"`, "size", `-1`, "$.files[0]"},
		{"root_case", "files", `"FILES"`, "FILES", `[]`, "$"},
		{"entry_case", "size", `"SIZE"`, "SIZE", `-1`, "$.files[0]"},
		{"root_escape", "files", `"\u0066iles"`, "files", `[]`, "$"},
		{"entry_escape", "path", `"\u0070ath"`, "path", `"missing.txt"`, "$.files[0]"},
		{"root_unicode_alias", "kind", `"Kind"`, "Kind", `""`, "$"},
		{"entry_unicode_alias", "size", `"ſize"`, "ſize", `-1`, "$.files[0]"},
		{"identical_value", "kind", `"kind"`, "kind", `"MANIFEST_KEYS_TEST"`, "$"},
	} {
		marker := fmt.Sprintf("%q:", tc.key)
		if bytes.Count(base, []byte(marker)) != 1 {
			t.Fatal("duplicate-key fixture marker is not unique")
		}
		raw := []byte(strings.Replace(string(base), marker, tc.spelling+":"+tc.firstValue+","+marker, 1))
		if bytes.Equal(raw, base) || !json.Valid(raw) {
			t.Fatal("duplicate-key fixture did not create valid changed JSON")
		}
		// Ordinary decoding intentionally stays permissive. Its projection must
		// equal the valid manifest, showing the overwritten declaration is hidden.
		var projection Manifest
		if err := jsonx.DecodeOne(raw, &projection, true); err != nil {
			t.Fatalf("fixture must reach ordinary last-value decoding: %v", err)
		}
		projectedBytes, err := json.Marshal(projection)
		if err != nil || !bytes.Equal(projectedBytes, base) {
			t.Fatal("ambiguous fixture did not preserve the final typed projection")
		}
		root, zipPath := artifactKeyFixture(t, raw, "safe.txt")
		want := fmt.Sprintf("duplicate JSON object key at %s: %q and %q", tc.location, tc.decodedFirst, tc.key)
		t.Run(tc.name+"_directory", func(t *testing.T) {
			err := VerifyExtracted(root)
			if err == nil {
				t.Fatal("ambiguous manifest accepted by VerifyExtracted")
			}
			if err.Error() != "read artifact manifest: "+want {
				t.Fatalf("wrong directory-manifest guard: %v; want %s", err, want)
			}
		})
		t.Run(tc.name+"_zip", func(t *testing.T) {
			audit, err := AuditZIP(zipPath, 64*1024)
			if err != nil {
				t.Fatal(err)
			}
			if audit.Passed {
				t.Fatal("ambiguous manifest accepted by AuditZIP")
			}
			if audit.Entries != 2 || audit.TotalBytes != int64(len(raw)+len(artifactKeyPayload)) || audit.FilesVerified != 0 ||
				!slices.Equal(audit.Problems, []string{"invalid artifact manifest: " + want}) {
				t.Fatalf("ambiguous manifest reached payload verification or wrong guard fired: %+v", audit)
			}
		})
	}
}

func TestArtifactManifestKeyPolicyControls(t *testing.T) {
	base := string(artifactKeyManifest(t, "safe.txt"))
	for _, tc := range []struct {
		name, raw, problem string
		names              []string
	}{
		{"canonical", base, "", []string{"safe.txt"}},
		{"bom_whitespace", "\ufeff \n" + base + " \t\n", "", []string{"safe.txt"}},
		{"single_case_aliases", strings.Replace(strings.Replace(base, `"files":`, `"FILES":`, 1), `"size":`, `"SIZE":`, 1), "", []string{"safe.txt"}},
		{"single_escaped_keys", strings.Replace(strings.Replace(base, `"files":`, `"\u0066iles":`, 1), `"path":`, `"\u0070ath":`, 1), "", []string{"safe.txt"}},
		{"single_unicode_aliases", strings.Replace(strings.Replace(base, `"kind":`, `"Kind":`, 1), `"size":`, `"ſize":`, 1), "", []string{"safe.txt"}},
		{"separate_entry_objects", string(artifactKeyManifest(t, "safe.txt", "other.txt")), "", []string{"safe.txt", "other.txt"}},
		{"unknown_root", strings.Replace(base, "{", `{"future":true,`, 1), `json: unknown field "future"`, []string{"safe.txt"}},
		{"unknown_entry", strings.Replace(base, `"path":`, `"future":true,"path":`, 1), `json: unknown field "future"`, []string{"safe.txt"}},
		{"trailing_value", base + "\n{}", "JSON document contains multiple top-level values", []string{"safe.txt"}},
		{"whitespace_only", " \n\t ", "JSON document is empty", []string{"safe.txt"}},
		{"replacement_escape", strings.Replace(base, `"kind":"MANIFEST_KEYS_TEST"`, `"kind":"\ufffd"`, 1), "JSON string contains Unicode replacement character U+FFFD", []string{"safe.txt"}},
	} {
		root, zipPath := artifactKeyFixture(t, []byte(tc.raw), tc.names...)
		t.Run(tc.name+"_directory", func(t *testing.T) {
			err := VerifyExtracted(root)
			if tc.problem == "" {
				if err != nil {
					t.Fatalf("valid manifest control rejected: %v", err)
				}
			} else if err == nil || err.Error() != "read artifact manifest: "+tc.problem {
				t.Fatalf("directory decoder policy changed: %v; want %s", err, tc.problem)
			}
		})
		t.Run(tc.name+"_zip", func(t *testing.T) {
			audit, err := AuditZIP(zipPath, 64*1024)
			if err != nil || audit.Passed != (tc.problem == "") || audit.Entries != len(tc.names)+1 ||
				audit.TotalBytes != int64(len(tc.raw)+len(tc.names)*len(artifactKeyPayload)) {
				t.Fatalf("ZIP decoder policy/accounting changed: %+v err=%v", audit, err)
			}
			if tc.problem == "" {
				if audit.FilesVerified != len(tc.names) || len(audit.Problems) != 0 {
					t.Fatalf("valid manifest verification changed: %+v", audit)
				}
			} else if audit.FilesVerified != 0 || !slices.Equal(audit.Problems, []string{"invalid artifact manifest: " + tc.problem}) {
				t.Fatalf("invalid manifest control changed: %+v", audit)
			}
		})
	}
}

func TestVerifyExtractedManifestReadErrors(t *testing.T) {
	for _, mode := range []string{"missing", "directory", "empty"} {
		t.Run(mode, func(t *testing.T) {
			root := t.TempDir()
			manifest := filepath.Join(root, ManifestName)
			switch mode {
			case "directory":
				if err := os.Mkdir(manifest, 0o700); err != nil {
					t.Fatal(err)
				}
			case "empty":
				if err := os.WriteFile(manifest, nil, 0o600); err != nil {
					t.Fatal(err)
				}
			}
			err := VerifyExtracted(root)
			if err == nil || !strings.HasPrefix(err.Error(), "read artifact manifest: ") {
				t.Fatalf("manifest read wrapper lost: %v", err)
			}
			switch mode {
			case "missing":
				var pathErr *os.PathError
				if !errors.Is(err, os.ErrNotExist) || !errors.As(err, &pathErr) || pathErr.Path != manifest {
					t.Fatalf("missing-manifest cause lost: %v", err)
				}
			case "directory":
				if err.Error() != "read artifact manifest: not a regular file: "+manifest {
					t.Fatalf("regular-file guard changed: %v", err)
				}
			case "empty":
				if err.Error() != "read artifact manifest: JSON document is empty" {
					t.Fatalf("empty-manifest guard changed: %v", err)
				}
			}
		})
	}
}
