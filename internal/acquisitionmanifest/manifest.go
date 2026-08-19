package acquisitionmanifest

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"sort"
	"strconv"
	"strings"

	"skyrimmodops/supervisor/internal/proposalpipeline"
)

const (
	SelectionSchemaVersion = "modops.event101-nexus-file-selection.v1"
	ResultSchemaVersion    = "modops.event101-acquisition-manifest.v1"
	ProviderNexus          = "nexusmods"
)

type SelectionSet struct {
	SchemaVersion string            `json:"schema_version"`
	GameDomain    string            `json:"game_domain"`
	Records       []SelectionRecord `json:"records"`
}

type SelectionRecord struct {
	GameScopedID   int64  `json:"game_scoped_id"`
	FileID         int64  `json:"file_id"`
	FileName       string `json:"file_name"`
	Version        string `json:"version"`
	ReviewComplete bool   `json:"review_complete"`
}

type Entry struct {
	CandidateID  string `json:"candidate_id"`
	GameScopedID int64  `json:"game_scoped_id"`
	FileID       int64  `json:"file_id"`
	FileName     string `json:"file_name"`
	Version      string `json:"version"`
}

type Result struct {
	SchemaVersion            string  `json:"schema_version"`
	Provider                 string  `json:"provider"`
	GameDomain               string  `json:"game_domain"`
	ProposalSHA256           string  `json:"proposal_sha256"`
	FileSelectionSHA256      string  `json:"file_selection_sha256"`
	Entries                  []Entry `json:"entries"`
	ProposalOnly             bool    `json:"proposal_only"`
	ProviderCallsMade        bool    `json:"provider_calls_made"`
	DownloadAuthorized       bool    `json:"mod_download_authorized"`
	FormalProfileWrite       bool    `json:"formal_profile_write_authorized"`
	ModActivation            bool    `json:"mod_activation_authorized"`
	LOOTApply                bool    `json:"loot_apply_authorized"`
	LoadOrderApply           bool    `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation bool    `json:"cloud_automatic_invocation"`
}

func Build(proposalBytes, selectionBytes []byte) (Result, error) {
	var proposal proposalpipeline.Result
	if err := decodeStrict("proposal pipeline result", proposalBytes, &proposal); err != nil {
		return Result{}, err
	}
	var selections SelectionSet
	if err := decodeStrict("file selection", selectionBytes, &selections); err != nil {
		return Result{}, err
	}
	if err := validateProposal(proposal); err != nil {
		return Result{}, err
	}
	if err := validateSelectionSet(selections); err != nil {
		return Result{}, err
	}

	selectedIDs := make(map[int64]string, len(proposal.Proposal.Selected))
	for _, selected := range proposal.Proposal.Selected {
		gameDomain, gameScopedID, err := parseCandidateID(selected.ID)
		if err != nil {
			return Result{}, err
		}
		if gameDomain != selections.GameDomain {
			return Result{}, fmt.Errorf("candidate %q game domain does not match file selection", selected.ID)
		}
		if _, exists := selectedIDs[gameScopedID]; exists {
			return Result{}, fmt.Errorf("proposal repeats game_scoped_id %d", gameScopedID)
		}
		selectedIDs[gameScopedID] = selected.ID
	}
	if len(selectedIDs) == 0 {
		return Result{}, errors.New("proposal selected set is empty")
	}

	records := make(map[int64]SelectionRecord, len(selections.Records))
	for _, record := range selections.Records {
		if _, exists := records[record.GameScopedID]; exists {
			return Result{}, fmt.Errorf("file selection repeats game_scoped_id %d", record.GameScopedID)
		}
		if _, selected := selectedIDs[record.GameScopedID]; !selected {
			return Result{}, fmt.Errorf("file selection includes unselected game_scoped_id %d", record.GameScopedID)
		}
		records[record.GameScopedID] = record
	}
	if len(records) != len(selectedIDs) {
		return Result{}, errors.New("file selection does not cover every selected proposal entry")
	}

	entries := make([]Entry, 0, len(selectedIDs))
	for gameScopedID, candidateID := range selectedIDs {
		record, ok := records[gameScopedID]
		if !ok {
			return Result{}, fmt.Errorf("missing file selection for game_scoped_id %d", gameScopedID)
		}
		entries = append(entries, Entry{
			CandidateID:  candidateID,
			GameScopedID: gameScopedID,
			FileID:       record.FileID,
			FileName:     strings.TrimSpace(record.FileName),
			Version:      strings.TrimSpace(record.Version),
		})
	}
	sort.Slice(entries, func(i, j int) bool { return entries[i].CandidateID < entries[j].CandidateID })

	return Result{
		SchemaVersion:            ResultSchemaVersion,
		Provider:                 ProviderNexus,
		GameDomain:               selections.GameDomain,
		ProposalSHA256:           sha256Upper(proposalBytes),
		FileSelectionSHA256:      sha256Upper(selectionBytes),
		Entries:                  entries,
		ProposalOnly:             true,
		ProviderCallsMade:        false,
		DownloadAuthorized:       false,
		FormalProfileWrite:       false,
		ModActivation:            false,
		LOOTApply:                false,
		LoadOrderApply:           false,
		CloudAutomaticInvocation: false,
	}, nil
}

func validateProposal(proposal proposalpipeline.Result) error {
	if proposal.SchemaVersion != proposalpipeline.SchemaVersion {
		return fmt.Errorf("unexpected proposal pipeline schema %q", proposal.SchemaVersion)
	}
	if !proposal.ProposalOnly || proposal.ProviderCallsMade || proposal.DownloadAuthorized || proposal.FormalProfileWrite || proposal.ModActivation || proposal.LOOTApply || proposal.LoadOrderApply || proposal.CloudAutomaticInvocation {
		return errors.New("proposal pipeline safety boundary is open")
	}
	if !proposal.Proposal.ProposalOnly || proposal.Proposal.FormalProfileWrite || proposal.Proposal.ModActivation || proposal.Proposal.LOOTApply || proposal.Proposal.LoadOrderApply || proposal.Proposal.CloudAutoInvocation {
		return errors.New("planner proposal safety boundary is open")
	}
	return nil
}

func validateSelectionSet(selections SelectionSet) error {
	if selections.SchemaVersion != SelectionSchemaVersion {
		return fmt.Errorf("unexpected file selection schema %q", selections.SchemaVersion)
	}
	if strings.TrimSpace(selections.GameDomain) == "" {
		return errors.New("file selection game_domain is required")
	}
	if len(selections.Records) == 0 {
		return errors.New("file selection records are empty")
	}
	for _, record := range selections.Records {
		if record.GameScopedID <= 0 || record.FileID <= 0 {
			return errors.New("file selection identifiers must be positive")
		}
		if strings.TrimSpace(record.FileName) == "" || strings.TrimSpace(record.Version) == "" {
			return fmt.Errorf("file selection %d requires file_name and version", record.GameScopedID)
		}
		if !record.ReviewComplete {
			return fmt.Errorf("file selection %d is not review_complete", record.GameScopedID)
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

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
