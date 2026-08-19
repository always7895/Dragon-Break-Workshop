package nexusresolver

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
	"sort"
	"strconv"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
)

const (
	SchemaVersion      = "modops.event102-nexus-link-resolution.v1"
	DefaultV1BaseURL   = "https://api.nexusmods.com/v1"
	DefaultAppName     = "Skyrim-ModOps-Development"
	DefaultAppVersion  = "0.102.0-dev"
	DefaultMaxBodySize = int64(1 << 20)
)

var (
	ErrMissingAPIKey    = errors.New("Nexus Mods API key is required")
	ErrRateLimited      = errors.New("Nexus Mods API rate limit reached")
	ErrResponseTooLarge = errors.New("Nexus Mods download-link response exceeds the configured limit")
)

type Client struct {
	HTTP               *http.Client
	V1BaseURL          string
	ApplicationName    string
	ApplicationVersion string
	MaxResponseBytes   int64
}

type Result struct {
	SchemaVersion             string  `json:"schema_version"`
	Provider                  string  `json:"provider"`
	GameDomain                string  `json:"game_domain"`
	AcquisitionManifestSHA256 string  `json:"acquisition_manifest_sha256"`
	Entries                   []Entry `json:"entries"`
	ProposalOnly              bool    `json:"proposal_only"`
	ProviderCallsMade         bool    `json:"provider_calls_made"`
	EphemeralLinksResolved    bool    `json:"ephemeral_download_links_resolved"`
	DownloadURLsPersisted     bool    `json:"download_urls_persisted"`
	DownloadAuthorized        bool    `json:"mod_download_authorized"`
	FormalProfileWrite        bool    `json:"formal_profile_write_authorized"`
	ModActivation             bool    `json:"mod_activation_authorized"`
	LOOTApply                 bool    `json:"loot_apply_authorized"`
	LoadOrderApply            bool    `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation  bool    `json:"cloud_automatic_invocation"`
}

type Entry struct {
	CandidateID   string   `json:"candidate_id"`
	GameScopedID  int64    `json:"game_scoped_id"`
	FileID        int64    `json:"file_id"`
	LinkCount     int      `json:"link_count"`
	LinkSetSHA256 string   `json:"link_set_sha256"`
	URLs          []string `json:"-"`
}

type downloadLink struct {
	Name      string `json:"name"`
	ShortName string `json:"short_name"`
	URI       string `json:"URI"`
}

func NewClient() *Client {
	return &Client{
		HTTP: &http.Client{
			Timeout: 20 * time.Second,
			CheckRedirect: func(_ *http.Request, _ []*http.Request) error {
				return http.ErrUseLastResponse
			},
		},
		V1BaseURL:          DefaultV1BaseURL,
		ApplicationName:    DefaultAppName,
		ApplicationVersion: DefaultAppVersion,
		MaxResponseBytes:   DefaultMaxBodySize,
	}
}

func (c *Client) Resolve(ctx context.Context, manifestBytes []byte, apiKey string) (Result, error) {
	if strings.TrimSpace(apiKey) == "" {
		return Result{}, ErrMissingAPIKey
	}
	var manifest acquisitionmanifest.Result
	if err := decodeStrict("acquisition manifest", manifestBytes, &manifest); err != nil {
		return Result{}, err
	}
	if err := validateManifest(manifest); err != nil {
		return Result{}, err
	}

	entries := append([]acquisitionmanifest.Entry(nil), manifest.Entries...)
	sort.Slice(entries, func(i, j int) bool { return entries[i].CandidateID < entries[j].CandidateID })
	resolved := make([]Entry, 0, len(entries))
	for _, item := range entries {
		urls, err := c.resolveOne(ctx, manifest.GameDomain, item.GameScopedID, item.FileID, apiKey)
		if err != nil {
			return Result{}, fmt.Errorf("resolve Nexus download links for candidate %q: %w", item.CandidateID, err)
		}
		resolved = append(resolved, Entry{
			CandidateID:   item.CandidateID,
			GameScopedID:  item.GameScopedID,
			FileID:        item.FileID,
			LinkCount:     len(urls),
			LinkSetSHA256: hashLinkSet(urls),
			URLs:          urls,
		})
	}

	return Result{
		SchemaVersion:             SchemaVersion,
		Provider:                  acquisitionmanifest.ProviderNexus,
		GameDomain:                manifest.GameDomain,
		AcquisitionManifestSHA256: sha256Upper(manifestBytes),
		Entries:                   resolved,
		ProposalOnly:              true,
		ProviderCallsMade:         true,
		EphemeralLinksResolved:    true,
		DownloadURLsPersisted:     false,
		DownloadAuthorized:        false,
		FormalProfileWrite:        false,
		ModActivation:             false,
		LOOTApply:                 false,
		LoadOrderApply:            false,
		CloudAutomaticInvocation:  false,
	}, nil
}

func (c *Client) resolveOne(ctx context.Context, gameDomain string, modID, fileID int64, apiKey string) ([]string, error) {
	endpoint, err := endpointURL(c.V1BaseURL, gameDomain, modID, fileID)
	if err != nil {
		return nil, err
	}
	body, err := c.get(ctx, endpoint, apiKey)
	if err != nil {
		return nil, err
	}
	var links []downloadLink
	if err := json.Unmarshal(body, &links); err != nil {
		return nil, fmt.Errorf("decode Nexus Mods download-link response: %w", err)
	}
	if len(links) == 0 {
		return nil, errors.New("Nexus Mods download-link response contains no links")
	}

	unique := make(map[string]bool, len(links))
	urls := make([]string, 0, len(links))
	for _, link := range links {
		value := strings.TrimSpace(link.URI)
		if value == "" {
			return nil, errors.New("Nexus Mods download-link response contains an empty URI")
		}
		parsed, err := url.Parse(value)
		if err != nil || parsed.Scheme != "https" || parsed.Host == "" || parsed.User != nil || parsed.Fragment != "" {
			return nil, errors.New("Nexus Mods download-link response contains an unsafe URI")
		}
		if unique[value] {
			continue
		}
		unique[value] = true
		urls = append(urls, value)
	}
	if len(urls) == 0 {
		return nil, errors.New("Nexus Mods download-link response contains no usable links")
	}
	sort.Strings(urls)
	return urls, nil
}

func (c *Client) get(ctx context.Context, endpoint, apiKey string) ([]byte, error) {
	client := c.HTTP
	if client == nil {
		client = NewClient().HTTP
	}
	maxBytes := c.MaxResponseBytes
	if maxBytes <= 0 {
		maxBytes = DefaultMaxBodySize
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, endpoint, nil)
	if err != nil {
		return nil, errors.New("create Nexus Mods download-link request")
	}
	appName := strings.TrimSpace(c.ApplicationName)
	if appName == "" {
		appName = DefaultAppName
	}
	appVersion := strings.TrimSpace(c.ApplicationVersion)
	if appVersion == "" {
		appVersion = DefaultAppVersion
	}
	req.Header.Set("Accept", "application/json")
	req.Header.Set("Application-Name", appName)
	req.Header.Set("Application-Version", appVersion)
	req.Header.Set("APIKEY", apiKey)

	resp, err := client.Do(req)
	if err != nil {
		return nil, errors.New("Nexus Mods download-link request failed")
	}
	defer resp.Body.Close()
	if resp.StatusCode == http.StatusTooManyRequests {
		return nil, ErrRateLimited
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, fmt.Errorf("Nexus Mods download-link request returned HTTP %d", resp.StatusCode)
	}

	limited := io.LimitReader(resp.Body, maxBytes+1)
	body, err := io.ReadAll(limited)
	if err != nil {
		return nil, errors.New("read Nexus Mods download-link response")
	}
	if int64(len(body)) > maxBytes {
		return nil, ErrResponseTooLarge
	}
	return body, nil
}

func validateManifest(manifest acquisitionmanifest.Result) error {
	if manifest.SchemaVersion != acquisitionmanifest.ResultSchemaVersion {
		return fmt.Errorf("unexpected acquisition manifest schema %q", manifest.SchemaVersion)
	}
	if manifest.Provider != acquisitionmanifest.ProviderNexus {
		return fmt.Errorf("unsupported acquisition manifest provider %q", manifest.Provider)
	}
	if err := validateGameDomain(manifest.GameDomain); err != nil {
		return err
	}
	if !manifest.ProposalOnly || manifest.ProviderCallsMade || manifest.DownloadAuthorized || manifest.FormalProfileWrite || manifest.ModActivation || manifest.LOOTApply || manifest.LoadOrderApply || manifest.CloudAutomaticInvocation {
		return errors.New("acquisition manifest safety boundary is open")
	}
	if !validSHA256(manifest.ProposalSHA256) || !validSHA256(manifest.FileSelectionSHA256) {
		return errors.New("acquisition manifest input SHA-256 binding is invalid")
	}
	if len(manifest.Entries) == 0 {
		return errors.New("acquisition manifest entries are empty")
	}
	seenCandidates := make(map[string]bool, len(manifest.Entries))
	seenFiles := make(map[string]bool, len(manifest.Entries))
	for _, item := range manifest.Entries {
		if strings.TrimSpace(item.CandidateID) == "" || item.GameScopedID <= 0 || item.FileID <= 0 || strings.TrimSpace(item.FileName) == "" || strings.TrimSpace(item.Version) == "" {
			return errors.New("acquisition manifest contains an incomplete entry")
		}
		gameDomain, gameScopedID, err := parseCandidateID(item.CandidateID)
		if err != nil {
			return err
		}
		if gameDomain != manifest.GameDomain || gameScopedID != item.GameScopedID {
			return fmt.Errorf("candidate %q does not match acquisition manifest identity", item.CandidateID)
		}
		if seenCandidates[item.CandidateID] {
			return fmt.Errorf("acquisition manifest repeats candidate %q", item.CandidateID)
		}
		seenCandidates[item.CandidateID] = true
		fileKey := strconv.FormatInt(item.GameScopedID, 10) + ":" + strconv.FormatInt(item.FileID, 10)
		if seenFiles[fileKey] {
			return errors.New("acquisition manifest repeats a Nexus mod/file identity")
		}
		seenFiles[fileKey] = true
	}
	return nil
}

func endpointURL(baseURL, gameDomain string, modID, fileID int64) (string, error) {
	if err := validateGameDomain(gameDomain); err != nil {
		return "", err
	}
	if modID <= 0 || fileID <= 0 {
		return "", errors.New("Nexus Mods mod_id and file_id must be positive")
	}
	base, err := url.Parse(strings.TrimRight(baseURL, "/"))
	if err != nil || base.Scheme == "" || base.Host == "" || base.User != nil || base.RawQuery != "" || base.Fragment != "" {
		return "", errors.New("invalid Nexus Mods API base URL")
	}
	hostname := strings.ToLower(base.Hostname())
	loopbackHTTP := base.Scheme == "http" && (hostname == "localhost" || hostname == "127.0.0.1" || hostname == "::1")
	if base.Scheme != "https" && !loopbackHTTP {
		return "", errors.New("Nexus Mods API base URL must use HTTPS")
	}
	base.Path = strings.TrimRight(base.Path, "/") + "/games/" + url.PathEscape(gameDomain) + "/mods/" + strconv.FormatInt(modID, 10) + "/files/" + strconv.FormatInt(fileID, 10) + "/download_link.json"
	return base.String(), nil
}

func validateGameDomain(gameDomain string) error {
	if strings.TrimSpace(gameDomain) == "" {
		return errors.New("Nexus Mods game domain is required")
	}
	for _, r := range gameDomain {
		if (r < 'a' || r > 'z') && (r < '0' || r > '9') && r != '-' {
			return fmt.Errorf("invalid Nexus Mods game domain %q", gameDomain)
		}
	}
	return nil
}

func parseCandidateID(candidateID string) (string, int64, error) {
	parts := strings.Split(candidateID, ":")
	if len(parts) != 3 || parts[0] != "nexus" || strings.TrimSpace(parts[1]) == "" {
		return "", 0, fmt.Errorf("unsupported candidate id %q", candidateID)
	}
	id, err := strconv.ParseInt(parts[2], 10, 64)
	if err != nil || id <= 0 {
		return "", 0, fmt.Errorf("invalid Nexus game_scoped_id in candidate %q", candidateID)
	}
	return parts[1], id, nil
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

func hashLinkSet(urls []string) string {
	return sha256Upper([]byte(strings.Join(urls, "\n")))
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
