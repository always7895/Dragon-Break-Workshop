package outputx

import (
	"archive/zip"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"hash/crc32"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const (
	ManifestName    = "ARTIFACT-MANIFEST.json"
	ManifestSchema  = "modops.artifact-manifest.v4.2.0"
	DefaultMaxBytes = int64(256 * 1024 * 1024)
)

// Apply the same raw-byte manifest limit to directory and ZIP verification.
const maxManifestBytes = int64(4 * 1024 * 1024)

type Entry struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
	Size   int64  `json:"size"`
}

type Manifest struct {
	SchemaVersion string    `json:"schema_version"`
	Product       string    `json:"product"`
	Version       string    `json:"version"`
	Kind          string    `json:"kind"`
	GeneratedAt   time.Time `json:"generated_at"`
	Files         []Entry   `json:"files"`
}

type Audit struct {
	Passed        bool     `json:"passed"`
	ZIPPath       string   `json:"zip_path"`
	SHA256        string   `json:"sha256"`
	Entries       int      `json:"entries"`
	TotalBytes    int64    `json:"total_uncompressed_bytes"`
	FilesVerified int      `json:"files_verified"`
	Problems      []string `json:"problems,omitempty"`
}

type Published struct {
	Directory string `json:"directory"`
	ZIP       string `json:"zip"`
	Audit     Audit  `json:"audit"`
}

type Transaction struct {
	FinalDir string
	WorkDir  string
	Kind     string
	closed   bool
}

// Begin creates a hidden same-volume staging directory. The caller writes only
// into WorkDir and calls Commit after all files are complete.
func Begin(finalDir, kind string) (*Transaction, error) {
	if strings.TrimSpace(finalDir) == "" || strings.TrimSpace(kind) == "" {
		return nil, errors.New("artifact final directory and kind are required")
	}
	finalAbs, err := filepath.Abs(finalDir)
	if err != nil {
		return nil, err
	}
	if err := filex.EnsureNoSymlinkComponents(filepath.Dir(finalAbs)); err != nil {
		return nil, err
	}
	if _, err := os.Lstat(finalAbs); !os.IsNotExist(err) {
		if err == nil {
			return nil, fmt.Errorf("artifact destination already exists: %s", finalAbs)
		}
		return nil, err
	}
	if _, err := os.Lstat(finalAbs + ".zip"); !os.IsNotExist(err) {
		if err == nil {
			return nil, fmt.Errorf("artifact ZIP destination already exists: %s.zip", finalAbs)
		}
		return nil, err
	}
	if err := os.MkdirAll(filepath.Dir(finalAbs), 0o700); err != nil {
		return nil, err
	}
	nonce, err := randomID(8)
	if err != nil {
		return nil, err
	}
	work := filepath.Join(filepath.Dir(finalAbs), ".partial-"+filepath.Base(finalAbs)+"-"+nonce)
	if err := os.Mkdir(work, 0o700); err != nil {
		return nil, err
	}
	return &Transaction{FinalDir: finalAbs, WorkDir: work, Kind: kind}, nil
}

func (t *Transaction) Abort() {
	if t == nil || t.closed {
		return
	}
	_ = os.RemoveAll(t.WorkDir)
	t.closed = true
}

func (t *Transaction) Commit() (published Published, resultErr error) {
	return t.commitWithRename(os.Rename)
}

// commitWithRename provides a per-call test seam, not a mutable global hook.
// Production still uses os.Rename; this does not add no-replace semantics.
func (t *Transaction) commitWithRename(rename func(string, string) error) (published Published, resultErr error) {
	phase, publication, cleanup := "ADMISSION", "UNKNOWN", "NOT_ATTEMPTED"
	// Registered first so diagnostics are captured after the existing abort
	// defer. Ignored cleanup errors cannot be called verified or absent.
	defer func() {
		if resultErr != nil {
			resultErr = newTransactionFailure(phase, publication, cleanup, resultErr)
		}
	}()
	if t == nil || t.closed {
		return published, errors.New("artifact transaction is closed")
	}
	defer func() {
		if !t.closed {
			t.Abort()
		}
	}()
	publication, cleanup = "NOT_PUBLISHED", "UNPROVEN"
	// Refresh Begin's absence checks before preparing output. These checks
	// do not make the later renames atomic or protect against later races.
	for _, destination := range []string{t.FinalDir, t.FinalDir + ".zip"} {
		if _, err := os.Lstat(destination); !os.IsNotExist(err) {
			if err != nil {
				return published, err
			}
			return published, fmt.Errorf("artifact destination already exists at commit: %s", destination)
		}
	}
	phase = "PREPARE"
	files, err := filex.WalkRegularFiles(t.WorkDir)
	if err != nil {
		return published, err
	}
	for _, rel := range files {
		if strings.EqualFold(rel, ManifestName) {
			return published, fmt.Errorf("caller must not create reserved %s", ManifestName)
		}
	}
	if len(files) == 0 {
		return published, errors.New("refusing to publish an empty artifact")
	}
	manifest, err := buildManifest(t.WorkDir, t.Kind, files)
	if err != nil {
		return published, err
	}
	if err := atomicx.WriteJSON(filepath.Join(t.WorkDir, ManifestName), manifest); err != nil {
		return published, err
	}
	if err := VerifyExtracted(t.WorkDir); err != nil {
		return published, fmt.Errorf("pre-ZIP artifact verification failed: %w", err)
	}

	phase = "ZIP_CREATE"
	tmpZIP := t.FinalDir + ".zip.partial"
	if err := writeDeterministicZIP(t.WorkDir, tmpZIP); err != nil {
		return published, err
	}
	phase = "ZIP_AUDIT"
	audit, err := AuditZIP(tmpZIP, DefaultMaxBytes)
	if err != nil {
		_ = os.Remove(tmpZIP)
		return published, err
	}
	if !audit.Passed {
		_ = os.Remove(tmpZIP)
		return published, fmt.Errorf("artifact ZIP audit failed: %v", audit.Problems)
	}
	phase, publication = "MOVE_DIRECTORY", "UNKNOWN"
	if err := rename(t.WorkDir, t.FinalDir); err != nil {
		_ = os.Remove(tmpZIP)
		return published, err
	}
	// Records only the successful first transition, not current path identity
	// or the outcome of any later move/rollback attempt.
	phase, publication = "MOVE_ZIP", "DIRECTORY_TRANSITION_RECORDED"
	if err := rename(tmpZIP, t.FinalDir+".zip"); err != nil {
		// A successful first move does not prove current pathname ownership.
		// Retain evidence instead of deleting the final/partial paths or
		// allowing deferred Abort to follow a redirected public WorkDir.
		// This closes only this handle, not copies or a shared lifecycle.
		cleanup = "RETAINED"
		t.closed = true
		return published, err
	}
	t.closed = true
	audit.ZIPPath = t.FinalDir + ".zip"
	published = Published{Directory: t.FinalDir, ZIP: t.FinalDir + ".zip", Audit: audit}
	return published, nil
}

func buildManifest(root, kind string, files []string) (Manifest, error) {
	m := Manifest{
		SchemaVersion: ManifestSchema,
		Product:       buildinfo.Product,
		Version:       buildinfo.Version,
		Kind:          kind,
		GeneratedAt:   time.Now().UTC(),
	}
	for _, rel := range files {
		clean, err := filex.ValidatePortableRelative(rel)
		if err != nil {
			return Manifest{}, err
		}
		abs := filepath.Join(root, filepath.FromSlash(clean))
		_, info, err := filex.RequireRegular(abs)
		if err != nil {
			return Manifest{}, err
		}
		h, err := hashx.File(abs)
		if err != nil {
			return Manifest{}, err
		}
		m.Files = append(m.Files, Entry{Path: clean, SHA256: h, Size: info.Size()})
	}
	sort.Slice(m.Files, func(i, j int) bool { return m.Files[i].Path < m.Files[j].Path })
	return m, nil
}

func VerifyExtracted(root string) error {
	rootAbs, _, err := filex.RequireDirectory(root)
	if err != nil {
		return err
	}
	manifestPath := filepath.Join(rootAbs, ManifestName)
	manifestData, err := jsonx.ReadFileBytes(manifestPath, maxManifestBytes)
	if err != nil {
		return fmt.Errorf("read artifact manifest: %w", err)
	}
	var manifest Manifest
	// Reject repeated fields, including case-folded decoder aliases.
	if err := jsonx.DecodeOneUnique(manifestData, &manifest, true, true); err != nil {
		return fmt.Errorf("read artifact manifest: %w", err)
	}
	if manifest.SchemaVersion != ManifestSchema || manifest.Product != buildinfo.Product || manifest.Version != buildinfo.Version || strings.TrimSpace(manifest.Kind) == "" {
		return errors.New("artifact manifest identity mismatch")
	}
	if len(manifest.Files) == 0 {
		return errors.New("artifact manifest contains no payload files")
	}
	actual, err := filex.WalkRegularFiles(rootAbs)
	if err != nil {
		return err
	}
	expected := map[string]Entry{}
	caseSeen := map[string]string{}
	for _, e := range manifest.Files {
		clean, err := filex.ValidatePortableRelative(e.Path)
		if err != nil {
			return err
		}
		if e.Size < 0 || len(e.SHA256) != 64 {
			return fmt.Errorf("invalid artifact manifest entry metadata: %s", clean)
		}
		key := strings.ToLower(clean)
		if prior, ok := caseSeen[key]; ok {
			return fmt.Errorf("duplicate/case-colliding artifact manifest paths: %s and %s", prior, clean)
		}
		caseSeen[key] = clean
		expected[clean] = e
	}
	payloadCount := 0
	for _, rel := range actual {
		if rel == ManifestName {
			continue
		}
		payloadCount++
		e, ok := expected[rel]
		if !ok {
			return fmt.Errorf("unmanifested artifact file: %s", rel)
		}
		abs := filepath.Join(rootAbs, filepath.FromSlash(rel))
		_, info, err := filex.RequireRegular(abs)
		if err != nil {
			return err
		}
		if info.Size() != e.Size {
			return fmt.Errorf("artifact size mismatch: %s", rel)
		}
		h, err := hashx.File(abs)
		if err != nil {
			return err
		}
		if !strings.EqualFold(h, e.SHA256) {
			return fmt.Errorf("artifact SHA-256 mismatch: %s", rel)
		}
		delete(expected, rel)
	}
	if payloadCount == 0 {
		return errors.New("artifact contains no payload files")
	}
	if len(expected) != 0 {
		var missing []string
		for rel := range expected {
			missing = append(missing, rel)
		}
		sort.Strings(missing)
		return fmt.Errorf("artifact payload missing: %s", strings.Join(missing, ", "))
	}
	return nil
}

// AuditZIP checks an artifact archive within a positive uncompressed-byte limit.
// Failed member reads still consume their admitted declared-byte budget.
// Invalid limits are rejected before filesystem access.
func AuditZIP(zipPath string, maxBytes int64) (Audit, error) {
	a := Audit{ZIPPath: zipPath}
	if maxBytes <= 0 {
		return a, errors.New("ZIP expansion limit must be positive")
	}
	abs, _, err := filex.RequireRegular(zipPath)
	if err != nil {
		return a, err
	}
	a.SHA256, err = hashx.File(abs)
	if err != nil {
		return a, err
	}
	zr, err := zip.OpenReader(abs)
	if err != nil {
		return a, err
	}
	defer zr.Close()
	if len(zr.File) < 2 {
		a.Problems = append(a.Problems, "ZIP does not contain manifest plus payload")
	}
	seen := map[string]string{}
	payload := map[string]Entry{}
	var manifestData []byte
	var declaredReadBytes int64
	for _, f := range zr.File {
		// Validate original header bytes; normalization would change the
		// manifest identity before the portable-path guard can reject it.
		name, err := filex.ValidatePortableRelative(f.Name)
		if err != nil {
			a.Problems = append(a.Problems, err.Error())
			continue
		}
		key := strings.ToLower(name)
		if prior, ok := seen[key]; ok {
			a.Problems = append(a.Problems, "duplicate/case-colliding ZIP paths: "+prior+" and "+name)
		}
		seen[key] = name
		// Artifact ZIPs must be unencrypted. The reader does not enforce
		// encryption, strong-encryption or masked-header flag semantics.
		if f.Flags&(1<<0|1<<6|1<<13) != 0 {
			a.Problems = append(a.Problems, "encrypted ZIP entry is not supported: "+name)
			continue
		}
		// Support compression-option, descriptor, and UTF-8 flags only.
		// Do not silently interpret other format flags as ordinary data.
		if f.Flags&^uint16(1<<1|1<<2|1<<3|1<<11) != 0 {
			a.Problems = append(a.Problems, "unsupported ZIP entry flags: "+name)
			continue
		}
		mode := f.Mode()
		if f.FileInfo().IsDir() || mode&os.ModeSymlink != 0 || !mode.IsRegular() {
			a.Problems = append(a.Problems, "non-regular ZIP entry: "+name)
			continue
		}
		if f.UncompressedSize64 > uint64(maxBytes) || declaredReadBytes > maxBytes-int64(f.UncompressedSize64) {
			a.Problems = append(a.Problems, "ZIP expansion limit exceeded")
			continue
		}
		// Match the raw manifest-byte budget used by directory verification.
		if name == ManifestName && f.UncompressedSize64 > uint64(maxManifestBytes) {
			a.Problems = append(a.Problems, fmt.Sprintf("artifact manifest exceeds %d bytes", maxManifestBytes))
			continue
		}
		// Reserve declared bytes before opening; failure must not refund the
		// read budget. Audit totals continue to count only verified members.
		declaredReadBytes += int64(f.UncompressedSize64)
		r, err := f.Open()
		if err != nil {
			a.Problems = append(a.Problems, name+": "+err.Error())
			continue
		}
		data, readErr := io.ReadAll(io.LimitReader(r, int64(f.UncompressedSize64)+1))
		closeErr := r.Close()
		// archive/zip may treat a zero CRC without a data descriptor as
		// unspecified. Artifact entries must match even a zero checksum.
		if readErr != nil || closeErr != nil || uint64(len(data)) != f.UncompressedSize64 || (f.CRC32 == 0 && crc32.ChecksumIEEE(data) != 0) {
			a.Problems = append(a.Problems, name+": CRC/read/size verification failed")
			continue
		}
		a.TotalBytes += int64(len(data))
		a.Entries++
		if name == ManifestName {
			manifestData = data
		} else {
			payload[name] = Entry{Path: name, SHA256: hashx.Bytes(data), Size: int64(len(data))}
		}
	}
	// Artifact entries must be files, never implicit directories for other
	// entries. Check the complete name set so archive order cannot hide a
	// conflict, and retain the existing lowercase comparison policy.
	for key, name := range seen {
		for parent := key; ; {
			slash := strings.LastIndexByte(parent, '/')
			if slash < 0 {
				break
			}
			parent = parent[:slash]
			if prior, ok := seen[parent]; ok {
				a.Problems = append(a.Problems, "ZIP file/directory path conflict: "+prior+" and "+name)
			}
		}
	}
	if len(manifestData) == 0 {
		a.Problems = append(a.Problems, "artifact manifest missing from ZIP")
	} else {
		var manifest Manifest
		if err := jsonx.DecodeOneUnique(manifestData, &manifest, true, true); err != nil {
			a.Problems = append(a.Problems, "invalid artifact manifest: "+err.Error())
		} else {
			if manifest.SchemaVersion != ManifestSchema || manifest.Product != buildinfo.Product || manifest.Version != buildinfo.Version || strings.TrimSpace(manifest.Kind) == "" {
				a.Problems = append(a.Problems, "artifact manifest identity mismatch")
			}
			manifestSeen := map[string]string{}
			for _, expected := range manifest.Files {
				clean, pathErr := filex.ValidatePortableRelative(expected.Path)
				if pathErr != nil {
					a.Problems = append(a.Problems, pathErr.Error())
					continue
				}
				key := strings.ToLower(clean)
				if prior, ok := manifestSeen[key]; ok {
					a.Problems = append(a.Problems, "duplicate/case-colliding manifest paths: "+prior+" and "+clean)
					continue
				}
				manifestSeen[key] = clean
				actual, ok := payload[clean]
				if !ok {
					a.Problems = append(a.Problems, "ZIP payload missing: "+clean)
					continue
				}
				if actual.Size != expected.Size || !strings.EqualFold(actual.SHA256, expected.SHA256) {
					a.Problems = append(a.Problems, "ZIP payload manifest mismatch: "+clean)
					continue
				}
				a.FilesVerified++
				delete(payload, clean)
			}
			for extra := range payload {
				a.Problems = append(a.Problems, "unmanifested ZIP payload: "+extra)
			}
			if len(manifest.Files) == 0 {
				a.Problems = append(a.Problems, "artifact manifest contains no payload files")
			}
		}
	}
	sort.Strings(a.Problems)
	a.Passed = len(a.Problems) == 0 && a.Entries >= 2 && a.FilesVerified > 0
	return a, nil
}

func writeDeterministicZIP(root, out string) error {
	files, err := filex.WalkRegularFiles(root)
	if err != nil {
		return err
	}
	if len(files) < 2 {
		return errors.New("refusing to create an empty/incomplete ZIP")
	}
	f, err := os.OpenFile(out, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	ok := false
	defer func() {
		_ = f.Close()
		if !ok {
			_ = os.Remove(out)
		}
	}()
	zw := zip.NewWriter(f)
	fixed := time.Unix(0, 0).UTC()
	for _, rel := range files {
		abs := filepath.Join(root, filepath.FromSlash(rel))
		data, err := os.ReadFile(abs)
		if err != nil {
			_ = zw.Close()
			return err
		}
		h := &zip.FileHeader{Name: rel, Method: zip.Deflate, Modified: fixed}
		h.SetMode(0o600)
		w, err := zw.CreateHeader(h)
		if err != nil {
			_ = zw.Close()
			return err
		}
		if _, err := w.Write(data); err != nil {
			_ = zw.Close()
			return err
		}
	}
	if err := zw.Close(); err != nil {
		return err
	}
	if err := f.Sync(); err != nil {
		return err
	}
	if err := f.Close(); err != nil {
		return err
	}
	ok = true
	return nil
}

func randomID(n int) (string, error) {
	if n <= 0 {
		return "", errors.New("random ID length must be positive")
	}
	buf := make([]byte, n)
	if _, err := rand.Read(buf); err != nil {
		return "", fmt.Errorf("cryptographic random generation failed: %w", err)
	}
	return hex.EncodeToString(buf), nil
}
