package nexusdiscovery

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"
)

const (
	SchemaVersion      = "modops.event98-nexus-discovery.v1"
	ProviderNexusMods  = "nexusmods"
	ModeTrending       = "TRENDING"
	ModeUpdated        = "UPDATED"
	DefaultGameDomain  = "skyrimspecialedition"
	DefaultV3BaseURL   = "https://api.nexusmods.com/v3"
	DefaultV1BaseURL   = "https://api.nexusmods.com/v1"
	DefaultAppName     = "Skyrim-ModOps-Development"
	DefaultAppVersion  = "0.98.0-dev"
	DefaultMaxBodySize = int64(2 << 20)
)

var (
	ErrMissingAPIKey    = errors.New("Nexus Mods API key is required")
	ErrRateLimited      = errors.New("Nexus Mods API rate limit reached")
	ErrResponseTooLarge = errors.New("Nexus Mods API response exceeds the configured limit")
)

type UpdatedPeriod string

const (
	Period1Day   UpdatedPeriod = "1d"
	Period1Week  UpdatedPeriod = "1w"
	Period1Month UpdatedPeriod = "1m"
)

type Client struct {
	HTTP               *http.Client
	V3BaseURL          string
	V1BaseURL          string
	ApplicationName    string
	ApplicationVersion string
	MaxResponseBytes   int64
}

type Discovery struct {
	SchemaVersion            string     `json:"schema_version"`
	Provider                 string     `json:"provider"`
	GameDomain               string     `json:"game_domain"`
	Mode                     string     `json:"mode"`
	Period                   string     `json:"period,omitempty"`
	SourceAPI                string     `json:"source_api"`
	Mods                     []Mod      `json:"mods"`
	RateLimit                *RateLimit `json:"rate_limit,omitempty"`
	ProposalOnly             bool       `json:"proposal_only"`
	DownloadAuthorized       bool       `json:"mod_download_authorized"`
	FormalProfileWrite       bool       `json:"formal_profile_write_authorized"`
	ModActivation            bool       `json:"mod_activation_authorized"`
	LOOTApply                bool       `json:"loot_apply_authorized"`
	LoadOrderApply           bool       `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation bool       `json:"cloud_automatic_invocation"`
}

type Mod struct {
	GameScopedID     int64  `json:"game_scoped_id"`
	Name             string `json:"name,omitempty"`
	Version          string `json:"version,omitempty"`
	LatestFileUpdate int64  `json:"latest_file_update_unix,omitempty"`
	SourceAPI        string `json:"source_api"`
}

type RateLimit struct {
	DailyLimit      int `json:"daily_limit,omitempty"`
	DailyRemaining  int `json:"daily_remaining,omitempty"`
	HourlyLimit     int `json:"hourly_limit,omitempty"`
	HourlyRemaining int `json:"hourly_remaining,omitempty"`
}

func NewClient() *Client {
	return &Client{
		HTTP: &http.Client{
			Timeout: 20 * time.Second,
			CheckRedirect: func(_ *http.Request, _ []*http.Request) error {
				return http.ErrUseLastResponse
			},
		},
		V3BaseURL:          DefaultV3BaseURL,
		V1BaseURL:          DefaultV1BaseURL,
		ApplicationName:    DefaultAppName,
		ApplicationVersion: DefaultAppVersion,
		MaxResponseBytes:   DefaultMaxBodySize,
	}
}

func (c *Client) DiscoverTrending(ctx context.Context, gameDomain string) (Discovery, error) {
	if err := validateGameDomain(gameDomain); err != nil {
		return Discovery{}, err
	}
	endpoint, err := endpointURL(c.V3BaseURL, "/games/"+url.PathEscape(gameDomain)+"/trending-mods", nil)
	if err != nil {
		return Discovery{}, err
	}
	body, headers, err := c.get(ctx, endpoint, "")
	if err != nil {
		return Discovery{}, err
	}
	mods, err := decodeTrending(body)
	if err != nil {
		return Discovery{}, fmt.Errorf("decode Nexus Mods v3 trending response: %w", err)
	}
	return newDiscovery(gameDomain, ModeTrending, "", "v3", mods, parseRateLimit(headers)), nil
}

func (c *Client) DiscoverUpdated(ctx context.Context, gameDomain string, period UpdatedPeriod, apiKey string) (Discovery, error) {
	if err := validateGameDomain(gameDomain); err != nil {
		return Discovery{}, err
	}
	if !validPeriod(period) {
		return Discovery{}, fmt.Errorf("unsupported Nexus Mods update period %q", period)
	}
	if strings.TrimSpace(apiKey) == "" {
		return Discovery{}, ErrMissingAPIKey
	}
	query := url.Values{"period": []string{string(period)}}
	endpoint, err := endpointURL(c.V1BaseURL, "/games/"+url.PathEscape(gameDomain)+"/mods/updated.json", query)
	if err != nil {
		return Discovery{}, err
	}
	body, headers, err := c.get(ctx, endpoint, apiKey)
	if err != nil {
		return Discovery{}, err
	}
	var updates []struct {
		ModID            int64 `json:"mod_id"`
		LatestFileUpdate int64 `json:"latest_file_update"`
	}
	if err := json.Unmarshal(body, &updates); err != nil {
		return Discovery{}, fmt.Errorf("decode Nexus Mods v1 updated response: %w", err)
	}
	mods := make([]Mod, 0, len(updates))
	for _, update := range updates {
		if update.ModID <= 0 {
			return Discovery{}, errors.New("Nexus Mods v1 updated response contains an invalid mod_id")
		}
		mods = append(mods, Mod{
			GameScopedID:     update.ModID,
			LatestFileUpdate: update.LatestFileUpdate,
			SourceAPI:        "v1",
		})
	}
	return newDiscovery(gameDomain, ModeUpdated, string(period), "v1", mods, parseRateLimit(headers)), nil
}

func newDiscovery(gameDomain, mode, period, sourceAPI string, mods []Mod, rateLimit *RateLimit) Discovery {
	if mods == nil {
		mods = []Mod{}
	}
	return Discovery{
		SchemaVersion:            SchemaVersion,
		Provider:                 ProviderNexusMods,
		GameDomain:               gameDomain,
		Mode:                     mode,
		Period:                   period,
		SourceAPI:                sourceAPI,
		Mods:                     mods,
		RateLimit:                rateLimit,
		ProposalOnly:             true,
		DownloadAuthorized:       false,
		FormalProfileWrite:       false,
		ModActivation:            false,
		LOOTApply:                false,
		LoadOrderApply:           false,
		CloudAutomaticInvocation: false,
	}
}

func (c *Client) get(ctx context.Context, endpoint, apiKey string) ([]byte, http.Header, error) {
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
		return nil, nil, fmt.Errorf("create Nexus Mods request: %w", err)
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
	if apiKey != "" {
		req.Header.Set("APIKEY", apiKey)
	}

	resp, err := client.Do(req)
	if err != nil {
		return nil, nil, fmt.Errorf("Nexus Mods request failed: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode == http.StatusTooManyRequests {
		return nil, resp.Header.Clone(), ErrRateLimited
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, resp.Header.Clone(), fmt.Errorf("Nexus Mods request returned HTTP %d", resp.StatusCode)
	}

	limited := io.LimitReader(resp.Body, maxBytes+1)
	body, err := io.ReadAll(limited)
	if err != nil {
		return nil, resp.Header.Clone(), fmt.Errorf("read Nexus Mods response: %w", err)
	}
	if int64(len(body)) > maxBytes {
		return nil, resp.Header.Clone(), ErrResponseTooLarge
	}
	return body, resp.Header.Clone(), nil
}

func decodeTrending(body []byte) ([]Mod, error) {
	var envelope struct {
		Data json.RawMessage `json:"data"`
	}
	if err := json.Unmarshal(body, &envelope); err != nil {
		return nil, err
	}
	if len(envelope.Data) == 0 || string(envelope.Data) == "null" {
		return nil, errors.New("missing data")
	}
	var value any
	if err := json.Unmarshal(envelope.Data, &value); err != nil {
		return nil, err
	}
	items := findObjectSlice(value)
	if items == nil {
		return nil, errors.New("trending response does not contain a mod list")
	}
	mods := make([]Mod, 0, len(items))
	for _, item := range items {
		id := firstPositiveInt(item, "game_scoped_id", "mod_id", "id")
		if id <= 0 {
			return nil, errors.New("Nexus Mods v3 trending response contains an invalid mod identifier")
		}
		mods = append(mods, Mod{
			GameScopedID: id,
			Name:         firstString(item, "name", "mod_name"),
			Version:      firstString(item, "version"),
			SourceAPI:    "v3",
		})
	}
	return mods, nil
}

func findObjectSlice(value any) []map[string]any {
	switch typed := value.(type) {
	case []any:
		out := make([]map[string]any, 0, len(typed))
		for _, item := range typed {
			object, ok := item.(map[string]any)
			if !ok {
				return nil
			}
			out = append(out, object)
		}
		return out
	case map[string]any:
		for _, key := range []string{"mods", "items", "nodes", "results"} {
			if child, ok := typed[key]; ok {
				if out := findObjectSlice(child); out != nil {
					return out
				}
			}
		}
	}
	return nil
}

func firstPositiveInt(object map[string]any, keys ...string) int64 {
	for _, key := range keys {
		value, ok := object[key]
		if !ok {
			continue
		}
		switch typed := value.(type) {
		case float64:
			if typed > 0 && typed == float64(int64(typed)) {
				return int64(typed)
			}
		case string:
			parsed, err := strconv.ParseInt(typed, 10, 64)
			if err == nil && parsed > 0 {
				return parsed
			}
		}
	}
	return 0
}

func firstString(object map[string]any, keys ...string) string {
	for _, key := range keys {
		if value, ok := object[key].(string); ok {
			if trimmed := strings.TrimSpace(value); trimmed != "" {
				return trimmed
			}
		}
	}
	return ""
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

func validPeriod(period UpdatedPeriod) bool {
	switch period {
	case Period1Day, Period1Week, Period1Month:
		return true
	default:
		return false
	}
}

func endpointURL(baseURL, path string, query url.Values) (string, error) {
	base, err := url.Parse(strings.TrimRight(baseURL, "/"))
	if err != nil || base.Scheme == "" || base.Host == "" {
		return "", errors.New("invalid Nexus Mods API base URL")
	}
	base.Path = strings.TrimRight(base.Path, "/") + path
	base.RawQuery = query.Encode()
	return base.String(), nil
}

func parseRateLimit(headers http.Header) *RateLimit {
	result := RateLimit{
		DailyLimit:       headerInt(headers, "X-RL-Daily-Limit"),
		DailyRemaining:   headerInt(headers, "X-RL-Daily-Remaining"),
		HourlyLimit:      headerInt(headers, "X-RL-Hourly-Limit"),
		HourlyRemaining:  headerInt(headers, "X-RL-Hourly-Remaining"),
	}
	if result.DailyLimit == 0 && result.DailyRemaining == 0 && result.HourlyLimit == 0 && result.HourlyRemaining == 0 {
		return nil
	}
	return &result
}

func headerInt(headers http.Header, name string) int {
	value := strings.TrimSpace(headers.Get(name))
	if value == "" {
		return 0
	}
	parsed, err := strconv.Atoi(value)
	if err != nil || parsed < 0 {
		return 0
	}
	return parsed
}
