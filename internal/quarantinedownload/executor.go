package quarantinedownload

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/downloadplan"
	"skyrimmodops/supervisor/internal/nexusresolver"
)

const SchemaVersion = "modops.event104-quarantine-download-receipt.v1"

var (
	ErrLinkSetDrift       = errors.New("resolved Nexus link set drifted from the immutable download plan")
	ErrArchiveTooLarge    = errors.New("downloaded archive exceeds the configured byte limit")
	ErrQuarantineNotEmpty = errors.New("quarantine root must be new or empty")
)

type LinkResolver interface {
	Resolve(context.Context, []byte, string) (nexusresolver.Result, error)
}

type Executor struct {
	Resolver                  LinkResolver
	HTTP                      *http.Client
	AllowLoopbackHTTPForTests bool
}

type Options struct {
	QuarantineRoot  string
	MaxArchiveBytes int64
}

type Receipt struct {
	SchemaVersion             string  `json:"schema_version"`
	Provider                  string  `json:"provider"`
	GameDomain                string  `json:"game_domain"`
	AcquisitionManifestSHA256 string  `json:"acquisition_manifest_sha256"`
	DownloadPlanSHA256        string  `json:"download_plan_sha256"`
	Entries                   []Entry `json:"entries"`
	ExplicitInvocation        bool    `json:"explicit_operator_invocation"`
	ProviderCallsMade         bool    `json:"provider_calls_made"`
	FilesystemWritesMade      bool    `json:"filesystem_writes_made"`
	DownloadsCompleted        bool    `json:"mod_downloads_completed"`
	RawDownloadURLsPersisted  bool    `json:"raw_download_urls_persisted"`
	ArchivesExtracted         bool    `json:"archives_extracted"`
	FormalProfileWrite        bool    `json:"formal_profile_write_authorized"`
	ModActivation             bool    `json:"mod_activation_authorized"`
	LOOTApply                 bool    `json:"loot_apply_authorized"`
	LoadOrderApply            bool    `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation  bool    `json:"cloud_automatic_invocation"`
}

type Entry struct {
	CandidateID       string `json:"candidate_id"`
	GameScopedID      int64  `json:"game_scoped_id"`
	FileID            int64  `json:"file_id"`
	ArtifactKey       string `json:"artifact_key"`
	FinalRelativePath string `json:"final_relative_path"`
	SizeBytes         int64  `json:"size_bytes"`
	SHA256            string `json:"sha256"`
}

func (e *Executor) Execute(ctx context.Context, manifestBytes, planBytes []byte, apiKey string, options Options) (Receipt, error) {
	if strings.TrimSpace(apiKey) == "" {
		return Receipt{}, nexusresolver.ErrMissingAPIKey
	}
	if options.MaxArchiveBytes <= 0 {
		return Receipt{}, errors.New("max archive bytes must be positive")
	}
	var manifest acquisitionmanifest.Result
	if err := decodeStrict("acquisition manifest", manifestBytes, &manifest); err != nil {
		return Receipt{}, err
	}
	var plan downloadplan.Plan
	if err := decodeStrict("immutable download plan", planBytes, &plan); err != nil {
		return Receipt{}, err
	}
	if err := validateInputs(manifest, manifestBytes, plan); err != nil {
		return Receipt{}, err
	}
	root, err := prepareRoot(options.QuarantineRoot)
	if err != nil {
		return Receipt{}, err
	}

	resolver := e.Resolver
	if resolver == nil {
		resolver = nexusresolver.NewClient()
	}
	resolved, err := resolver.Resolve(ctx, manifestBytes, apiKey)
	if err != nil {
		return Receipt{}, err
	}
	resolvedByCandidate, err := validateLiveResolution(plan, resolved)
	if err != nil {
		return Receipt{}, err
	}

	created := make([]string, 0, len(plan.Entries))
	rollback := func(cause error) (Receipt, error) {
		var cleanupErrors []string
		for i := len(created) - 1; i >= 0; i-- {
			if err := os.Remove(created[i]); err != nil && !errors.Is(err, os.ErrNotExist) {
				cleanupErrors = append(cleanupErrors, err.Error())
			}
		}
		if len(cleanupErrors) != 0 {
			return Receipt{}, fmt.Errorf("%w; rollback failed", cause)
		}
		return Receipt{}, cause
	}

	entries := make([]Entry, 0, len(plan.Entries))
	for _, item := range plan.Entries {
		resolvedEntry := resolvedByCandidate[item.CandidateID]
		if len(resolvedEntry.URLs) == 0 {
			return rollback(fmt.Errorf("candidate %q has no in-memory download URLs", item.CandidateID))
		}
		partPath, err := safeJoin(root, item.QuarantineRelativePath)
		if err != nil {
			return rollback(err)
		}
		finalPath, err := safeJoin(root, item.FinalRelativePath)
		if err != nil {
			return rollback(err)
		}
		if err := os.MkdirAll(filepath.Dir(partPath), 0o700); err != nil {
			return rollback(errors.New("create quarantine directory"))
		}
		size, hash, err := e.downloadOne(ctx, resolvedEntry.URLs[0], partPath, options.MaxArchiveBytes)
		if err != nil {
			return rollback(fmt.Errorf("download candidate %q: %w", item.CandidateID, err))
		}
		created = append(created, partPath)
		if _, err := os.Stat(finalPath); err == nil {
			return rollback(fmt.Errorf("final quarantine archive already exists for candidate %q", item.CandidateID))
		} else if !errors.Is(err, os.ErrNotExist) {
			return rollback(errors.New("inspect final quarantine path"))
		}
		if err := os.Rename(partPath, finalPath); err != nil {
			return rollback(errors.New("finalize quarantine archive"))
		}
		created[len(created)-1] = finalPath
		entries = append(entries, Entry{
			CandidateID:       item.CandidateID,
			GameScopedID:      item.GameScopedID,
			FileID:            item.FileID,
			ArtifactKey:       item.ArtifactKey,
			FinalRelativePath: item.FinalRelativePath,
			SizeBytes:         size,
			SHA256:            hash,
		})
	}

	return Receipt{
		SchemaVersion:             SchemaVersion,
		Provider:                  manifest.Provider,
		GameDomain:                manifest.GameDomain,
		AcquisitionManifestSHA256: sha256Upper(manifestBytes),
		DownloadPlanSHA256:        sha256Upper(planBytes),
		Entries:                   entries,
		ExplicitInvocation:        true,
		ProviderCallsMade:         true,
		FilesystemWritesMade:      true,
		DownloadsCompleted:        true,
		RawDownloadURLsPersisted:  false,
		ArchivesExtracted:         false,
		FormalProfileWrite:        false,
		ModActivation:             false,
		LOOTApply:                 false,
		LoadOrderApply:            false,
		CloudAutomaticInvocation:  false,
	}, nil
}

func (e *Executor) downloadOne(ctx context.Context, rawURL, partPath string, maxBytes int64) (int64, string, error) {
	if err := validateDownloadURL(rawURL, e.AllowLoopbackHTTPForTests); err != nil {
		return 0, "", err
	}
	client := e.HTTP
	if client == nil {
		client = &http.Client{Timeout: 30 * time.Minute}
	}
	clientCopy := *client
	clientCopy.CheckRedirect = func(_ *http.Request, _ []*http.Request) error {
		return http.ErrUseLastResponse
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, rawURL, nil)
	if err != nil {
		return 0, "", errors.New("create archive download request")
	}
	resp, err := clientCopy.Do(req)
	if err != nil {
		return 0, "", errors.New("archive download request failed")
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return 0, "", fmt.Errorf("archive download returned HTTP %d", resp.StatusCode)
	}
	if resp.ContentLength > maxBytes {
		return 0, "", ErrArchiveTooLarge
	}

	file, err := os.OpenFile(partPath, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return 0, "", errors.New("create quarantine part file")
	}
	closed := false
	succeeded := false
	defer func() {
		if !closed {
			_ = file.Close()
		}
		if !succeeded {
			_ = os.Remove(partPath)
		}
	}()

	hash := sha256.New()
	limited := io.LimitReader(resp.Body, maxBytes+1)
	written, err := io.Copy(io.MultiWriter(file, hash), limited)
	if err != nil {
		return 0, "", errors.New("stream archive into quarantine")
	}
	if written > maxBytes {
		return 0, "", ErrArchiveTooLarge
	}
	if err := file.Sync(); err != nil {
		return 0, "", errors.New("sync quarantine part file")
	}
	if err := file.Close(); err != nil {
		return 0, "", errors.New("close quarantine part file")
	}
	closed = true
	succeeded = true
	return written, strings.ToUpper(hex.EncodeToString(hash.Sum(nil))), nil
}

func validateInputs(manifest acquisitionmanifest.Result, manifestBytes []byte, plan downloadplan.Plan) error {
	if manifest.SchemaVersion != acquisitionmanifest.ResultSchemaVersion || manifest.Provider != acquisitionmanifest.ProviderNexus || strings.TrimSpace(manifest.GameDomain) == "" || len(manifest.Entries) == 0 {
		return errors.New("acquisition manifest identity is invalid")
	}
	if !manifest.ProposalOnly || manifest.ProviderCallsMade || manifest.DownloadAuthorized || manifest.FormalProfileWrite || manifest.ModActivation || manifest.LOOTApply || manifest.LoadOrderApply || manifest.CloudAutomaticInvocation {
		return errors.New("acquisition manifest safety boundary is open")
	}
	if plan.SchemaVersion != downloadplan.SchemaVersion || plan.Provider != manifest.Provider || plan.GameDomain != manifest.GameDomain || len(plan.Entries) == 0 {
		return errors.New("immutable download plan identity is invalid")
	}
	if plan.AcquisitionManifestSHA256 != sha256Upper(manifestBytes) {
		return errors.New("immutable download plan is not bound to acquisition manifest bytes")
	}
	if !plan.PlanOnly || plan.ProviderCallsMade || plan.RawDownloadURLsPresent || plan.FilesystemWritesAuthorized || plan.DownloadAuthorized || plan.FormalProfileWrite || plan.ModActivation || plan.LOOTApply || plan.LoadOrderApply || plan.CloudAutomaticInvocation {
		return errors.New("immutable download plan safety boundary is open")
	}
	seen := make(map[string]bool, len(plan.Entries))
	for _, item := range plan.Entries {
		if strings.TrimSpace(item.CandidateID) == "" || item.GameScopedID <= 0 || item.FileID <= 0 || item.LinkCount <= 0 || !validSHA256(item.ExpectedLinkSetSHA256) || !validSHA256(item.ArtifactKey) {
			return errors.New("immutable download plan contains an incomplete entry")
		}
		if err := validateRelativePath(item.QuarantineRelativePath); err != nil {
			return err
		}
		if err := validateRelativePath(item.FinalRelativePath); err != nil {
			return err
		}
		if seen[item.CandidateID] {
			return fmt.Errorf("immutable download plan repeats candidate %q", item.CandidateID)
		}
		seen[item.CandidateID] = true
	}
	return nil
}

func validateLiveResolution(plan downloadplan.Plan, resolution nexusresolver.Result) (map[string]nexusresolver.Entry, error) {
	if resolution.SchemaVersion != nexusresolver.SchemaVersion || resolution.Provider != plan.Provider || resolution.GameDomain != plan.GameDomain || !resolution.ProposalOnly || !resolution.ProviderCallsMade || !resolution.EphemeralLinksResolved || resolution.DownloadURLsPersisted || resolution.DownloadAuthorized || resolution.FormalProfileWrite || resolution.ModActivation || resolution.LOOTApply || resolution.LoadOrderApply || resolution.CloudAutomaticInvocation {
		return nil, errors.New("live link resolution safety boundary is invalid")
	}
	byCandidate := make(map[string]nexusresolver.Entry, len(resolution.Entries))
	for _, item := range resolution.Entries {
		if _, exists := byCandidate[item.CandidateID]; exists {
			return nil, fmt.Errorf("live link resolution repeats candidate %q", item.CandidateID)
		}
		urls := append([]string(nil), item.URLs...)
		sort.Strings(urls)
		if len(urls) == 0 || item.LinkCount != len(urls) || hashLinkSet(urls) != item.LinkSetSHA256 {
			return nil, fmt.Errorf("live link resolution evidence invalid for candidate %q", item.CandidateID)
		}
		item.URLs = urls
		byCandidate[item.CandidateID] = item
	}
	if len(byCandidate) != len(plan.Entries) {
		return nil, errors.New("live link resolution does not exactly cover immutable download plan")
	}
	for _, planned := range plan.Entries {
		resolved, ok := byCandidate[planned.CandidateID]
		if !ok || resolved.GameScopedID != planned.GameScopedID || resolved.FileID != planned.FileID || resolved.LinkCount != planned.LinkCount {
			return nil, fmt.Errorf("live link resolution identity drift for candidate %q", planned.CandidateID)
		}
		if resolved.LinkSetSHA256 != planned.ExpectedLinkSetSHA256 {
			return nil, fmt.Errorf("%w for candidate %q", ErrLinkSetDrift, planned.CandidateID)
		}
	}
	return byCandidate, nil
}

func prepareRoot(value string) (string, error) {
	if strings.TrimSpace(value) == "" {
		return "", errors.New("quarantine root is required")
	}
	root, err := filepath.Abs(value)
	if err != nil {
		return "", errors.New("resolve quarantine root")
	}
	info, err := os.Lstat(root)
	switch {
	case errors.Is(err, os.ErrNotExist):
		if err := os.MkdirAll(root, 0o700); err != nil {
			return "", errors.New("create quarantine root")
		}
	case err != nil:
		return "", errors.New("inspect quarantine root")
	default:
		if info.Mode()&os.ModeSymlink != 0 || !info.IsDir() {
			return "", errors.New("quarantine root must be a real directory")
		}
		entries, err := os.ReadDir(root)
		if err != nil {
			return "", errors.New("read quarantine root")
		}
		if len(entries) != 0 {
			return "", ErrQuarantineNotEmpty
		}
	}
	return root, nil
}

func safeJoin(root, relative string) (string, error) {
	if err := validateRelativePath(relative); err != nil {
		return "", err
	}
	full := filepath.Join(root, filepath.FromSlash(relative))
	rel, err := filepath.Rel(root, full)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) || filepath.IsAbs(rel) {
		return "", errors.New("quarantine path escapes root")
	}
	return full, nil
}

func validateRelativePath(value string) error {
	if value == "" || strings.Contains(value, "\\") || strings.HasPrefix(value, "/") || strings.Contains(value, ":") {
		return fmt.Errorf("unsafe relative download path %q", value)
	}
	clean := filepath.ToSlash(filepath.Clean(filepath.FromSlash(value)))
	if clean != value || clean == "." || clean == ".." || strings.HasPrefix(clean, "../") {
		return fmt.Errorf("unsafe relative download path %q", value)
	}
	return nil
}

func validateDownloadURL(rawURL string, allowLoopbackHTTP bool) error {
	parsed, err := url.Parse(strings.TrimSpace(rawURL))
	if err != nil || parsed.Host == "" || parsed.User != nil || parsed.Fragment != "" {
		return errors.New("unsafe archive download URL")
	}
	if parsed.Scheme == "https" {
		return nil
	}
	host := strings.ToLower(parsed.Hostname())
	if allowLoopbackHTTP && parsed.Scheme == "http" && (host == "localhost" || host == "127.0.0.1" || host == "::1") {
		return nil
	}
	return errors.New("archive download URL must use HTTPS")
}

func decodeStrict(label string, data []byte, target any) error {
	if len(bytes.TrimSpace(data)) == 0 {
		return fmt.Errorf("%s is empty", label)
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return fmt.Errorf("decode %s: %w", label, err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		if err == nil {
			return fmt.Errorf("decode %s: multiple JSON values are not allowed", label)
		}
		return fmt.Errorf("decode %s: %w", label, err)
	}
	return nil
}

func hashLinkSet(urls []string) string {
	return sha256Upper([]byte(strings.Join(urls, "\n")))
}

func validSHA256(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, r := range value {
		if (r < '0' || r > '9') && (r < 'A' || r > 'F') {
			return false
		}
	}
	return true
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
