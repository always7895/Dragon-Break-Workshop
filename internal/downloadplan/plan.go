package downloadplan

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path"
	"sort"
	"strconv"
	"strings"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/nexusresolver"
)

const SchemaVersion = "modops.event103-immutable-quarantine-download-plan.v1"

type Plan struct {
	SchemaVersion              string  `json:"schema_version"`
	Provider                   string  `json:"provider"`
	GameDomain                 string  `json:"game_domain"`
	AcquisitionManifestSHA256  string  `json:"acquisition_manifest_sha256"`
	LinkResolutionSHA256       string  `json:"link_resolution_sha256"`
	Entries                    []Entry `json:"entries"`
	PlanOnly                   bool    `json:"plan_only"`
	ProviderCallsMade          bool    `json:"provider_calls_made"`
	RawDownloadURLsPresent     bool    `json:"raw_download_urls_present"`
	FilesystemWritesAuthorized bool    `json:"filesystem_writes_authorized"`
	DownloadAuthorized         bool    `json:"mod_download_authorized"`
	FormalProfileWrite         bool    `json:"formal_profile_write_authorized"`
	ModActivation              bool    `json:"mod_activation_authorized"`
	LOOTApply                  bool    `json:"loot_apply_authorized"`
	LoadOrderApply             bool    `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation   bool    `json:"cloud_automatic_invocation"`
}

type Entry struct {
	CandidateID            string `json:"candidate_id"`
	GameScopedID           int64  `json:"game_scoped_id"`
	FileID                 int64  `json:"file_id"`
	FileName               string `json:"file_name"`
	Version                string `json:"version"`
	LinkCount              int    `json:"link_count"`
	ExpectedLinkSetSHA256  string `json:"expected_link_set_sha256"`
	ArtifactKey            string `json:"artifact_key"`
	QuarantineRelativePath string `json:"quarantine_relative_path"`
	FinalRelativePath      string `json:"final_relative_path"`
}

func Build(manifestBytes, resolutionBytes []byte) (Plan, error) {
	var manifest acquisitionmanifest.Result
	if err := decodeStrict("acquisition manifest", manifestBytes, &manifest); err != nil {
		return Plan{}, err
	}
	var resolution nexusresolver.Result
	if err := decodeStrict("link resolution receipt", resolutionBytes, &resolution); err != nil {
		return Plan{}, err
	}
	if err := validateManifest(manifest); err != nil {
		return Plan{}, err
	}
	if err := validateResolution(resolution); err != nil {
		return Plan{}, err
	}
	manifestSHA := sha256Upper(manifestBytes)
	if resolution.AcquisitionManifestSHA256 != manifestSHA {
		return Plan{}, errors.New("link resolution receipt is not bound to the acquisition manifest bytes")
	}
	if resolution.Provider != manifest.Provider || resolution.GameDomain != manifest.GameDomain {
		return Plan{}, errors.New("link resolution receipt provider/game identity does not match acquisition manifest")
	}

	manifestByCandidate := make(map[string]acquisitionmanifest.Entry, len(manifest.Entries))
	for _, item := range manifest.Entries {
		if _, exists := manifestByCandidate[item.CandidateID]; exists {
			return Plan{}, fmt.Errorf("acquisition manifest repeats candidate %q", item.CandidateID)
		}
		manifestByCandidate[item.CandidateID] = item
	}
	resolutionByCandidate := make(map[string]nexusresolver.Entry, len(resolution.Entries))
	for _, item := range resolution.Entries {
		if _, exists := resolutionByCandidate[item.CandidateID]; exists {
			return Plan{}, fmt.Errorf("link resolution receipt repeats candidate %q", item.CandidateID)
		}
		resolutionByCandidate[item.CandidateID] = item
	}
	if len(manifestByCandidate) != len(resolutionByCandidate) {
		return Plan{}, errors.New("link resolution receipt does not exactly cover acquisition manifest entries")
	}

	candidateIDs := make([]string, 0, len(manifestByCandidate))
	for candidateID := range manifestByCandidate {
		candidateIDs = append(candidateIDs, candidateID)
	}
	sort.Strings(candidateIDs)
	entries := make([]Entry, 0, len(candidateIDs))
	seenArtifactKeys := make(map[string]bool, len(candidateIDs))
	for _, candidateID := range candidateIDs {
		manifestEntry := manifestByCandidate[candidateID]
		resolvedEntry, ok := resolutionByCandidate[candidateID]
		if !ok {
			return Plan{}, fmt.Errorf("missing link resolution for candidate %q", candidateID)
		}
		if manifestEntry.GameScopedID != resolvedEntry.GameScopedID || manifestEntry.FileID != resolvedEntry.FileID {
			return Plan{}, fmt.Errorf("candidate %q mod/file identity drift between manifest and link resolution", candidateID)
		}
		if resolvedEntry.LinkCount <= 0 || !validSHA256(resolvedEntry.LinkSetSHA256) {
			return Plan{}, fmt.Errorf("candidate %q has invalid link resolution evidence", candidateID)
		}
		artifactKey := artifactKey(manifest.Provider, manifest.GameDomain, manifestEntry)
		if seenArtifactKeys[artifactKey] {
			return Plan{}, fmt.Errorf("artifact key collision for candidate %q", candidateID)
		}
		seenArtifactKeys[artifactKey] = true
		quarantinePath := path.Join("quarantine", artifactKey+".part")
		finalPath := path.Join("quarantine", artifactKey+".archive")
		if err := validateRelativePath(quarantinePath); err != nil {
			return Plan{}, err
		}
		if err := validateRelativePath(finalPath); err != nil {
			return Plan{}, err
		}
		entries = append(entries, Entry{
			CandidateID:            candidateID,
			GameScopedID:           manifestEntry.GameScopedID,
			FileID:                 manifestEntry.FileID,
			FileName:               strings.TrimSpace(manifestEntry.FileName),
			Version:                strings.TrimSpace(manifestEntry.Version),
			LinkCount:              resolvedEntry.LinkCount,
			ExpectedLinkSetSHA256:  resolvedEntry.LinkSetSHA256,
			ArtifactKey:            artifactKey,
			QuarantineRelativePath: quarantinePath,
			FinalRelativePath:      finalPath,
		})
	}

	return Plan{
		SchemaVersion:              SchemaVersion,
		Provider:                   manifest.Provider,
		GameDomain:                 manifest.GameDomain,
		AcquisitionManifestSHA256:  manifestSHA,
		LinkResolutionSHA256:       sha256Upper(resolutionBytes),
		Entries:                    entries,
		PlanOnly:                   true,
		ProviderCallsMade:          false,
		RawDownloadURLsPresent:     false,
		FilesystemWritesAuthorized: false,
		DownloadAuthorized:         false,
		FormalProfileWrite:         false,
		ModActivation:              false,
		LOOTApply:                  false,
		LoadOrderApply:             false,
		CloudAutomaticInvocation:   false,
	}, nil
}

func validateManifest(manifest acquisitionmanifest.Result) error {
	if manifest.SchemaVersion != acquisitionmanifest.ResultSchemaVersion {
		return fmt.Errorf("unexpected acquisition manifest schema %q", manifest.SchemaVersion)
	}
	if manifest.Provider != acquisitionmanifest.ProviderNexus || strings.TrimSpace(manifest.GameDomain) == "" {
		return errors.New("unsupported acquisition manifest provider/game identity")
	}
	if len(manifest.Entries) == 0 {
		return errors.New("acquisition manifest entries are empty")
	}
	if !validSHA256(manifest.ProposalSHA256) || !validSHA256(manifest.FileSelectionSHA256) {
		return errors.New("acquisition manifest input SHA-256 binding is invalid")
	}
	if !manifest.ProposalOnly || manifest.ProviderCallsMade || manifest.DownloadAuthorized || manifest.FormalProfileWrite || manifest.ModActivation || manifest.LOOTApply || manifest.LoadOrderApply || manifest.CloudAutomaticInvocation {
		return errors.New("acquisition manifest safety boundary is open")
	}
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
		fileKey := strconv.FormatInt(item.GameScopedID, 10) + ":" + strconv.FormatInt(item.FileID, 10)
		if seenFiles[fileKey] {
			return errors.New("acquisition manifest repeats a Nexus mod/file identity")
		}
		seenFiles[fileKey] = true
	}
	return nil
}

func validateResolution(resolution nexusresolver.Result) error {
	if resolution.SchemaVersion != nexusresolver.SchemaVersion {
		return fmt.Errorf("unexpected link resolution schema %q", resolution.SchemaVersion)
	}
	if resolution.Provider != acquisitionmanifest.ProviderNexus || strings.TrimSpace(resolution.GameDomain) == "" {
		return errors.New("unsupported link resolution provider/game identity")
	}
	if len(resolution.Entries) == 0 || !validSHA256(resolution.AcquisitionManifestSHA256) {
		return errors.New("link resolution receipt is incomplete")
	}
	if !resolution.ProposalOnly || !resolution.ProviderCallsMade || !resolution.EphemeralLinksResolved || resolution.DownloadURLsPersisted || resolution.DownloadAuthorized || resolution.FormalProfileWrite || resolution.ModActivation || resolution.LOOTApply || resolution.LoadOrderApply || resolution.CloudAutomaticInvocation {
		return errors.New("link resolution receipt safety boundary is open")
	}
	for _, item := range resolution.Entries {
		if strings.TrimSpace(item.CandidateID) == "" || item.GameScopedID <= 0 || item.FileID <= 0 || item.LinkCount <= 0 || !validSHA256(item.LinkSetSHA256) {
			return errors.New("link resolution receipt contains an incomplete entry")
		}
		if len(item.URLs) != 0 {
			return errors.New("serialized link resolution receipt must not carry raw download URLs")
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

func artifactKey(provider, gameDomain string, item acquisitionmanifest.Entry) string {
	canonical := strings.Join([]string{
		provider,
		gameDomain,
		item.CandidateID,
		strconv.FormatInt(item.GameScopedID, 10),
		strconv.FormatInt(item.FileID, 10),
		strings.TrimSpace(item.FileName),
		strings.TrimSpace(item.Version),
	}, "\n")
	return sha256Upper([]byte(canonical))
}

func validateRelativePath(value string) error {
	if value == "" || strings.Contains(value, "\\") || strings.HasPrefix(value, "/") || strings.Contains(value, ":") {
		return fmt.Errorf("unsafe relative download path %q", value)
	}
	clean := path.Clean(value)
	if clean != value || clean == "." || clean == ".." || strings.HasPrefix(clean, "../") {
		return fmt.Errorf("unsafe relative download path %q", value)
	}
	return nil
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

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
