package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"
	"sort"
	"strings"
)

const ReplacementProviderEvidenceSchemaVersion = "modops.event142-replacement-provider-evidence.v1"

const (
	maxReplacementProviderAssertions    = 512
	maxReplacementProviderSources       = 64
	maxReplacementProviderDisagreements = 64
)

var requiredReplacementProviderDimensions = []string{
	"maintenance",
	"provenance",
	"release_channel",
	"support",
	"trust",
	"visibility",
}

type ReplacementProviderEvidenceBundle struct {
	SchemaVersion                  string                            `json:"schema_version"`
	CandidateID                    string                            `json:"candidate_id"`
	CandidateIdentitySHA256        string                            `json:"candidate_identity_sha256"`
	EvaluationUnix                 int64                             `json:"evaluation_unix"`
	ReusableUntilUnix              int64                             `json:"reusable_until_unix"`
	Assertions                     []ReplacementProviderAssertion    `json:"assertions"`
	Disagreements                  []ReplacementProviderDisagreement `json:"disagreements,omitempty"`
	BundleSHA256                   string                            `json:"bundle_sha256"`
	ProposalOnly                   bool                              `json:"proposal_only"`
	AutomaticReplacementAuthorized bool                              `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized    bool                              `json:"automatic_deletion_authorized"`
	FilesystemWriteAuthorized      bool                              `json:"filesystem_write_authorized"`
	NetworkCallsAuthorized         bool                              `json:"network_calls_authorized"`
	RuntimeSupervisorIntegration   bool                              `json:"runtime_supervisor_integration_authorized"`
}

type ReplacementProviderAssertion struct {
	Dimension            string `json:"dimension"`
	SourceID             string `json:"source_id"`
	State                string `json:"state"`
	ObservedUnix         int64  `json:"observed_unix"`
	TTLSeconds           int64  `json:"ttl_seconds"`
	EvidenceSHA256       string `json:"evidence_sha256"`
	ReviewEvidenceSHA256 string `json:"review_evidence_sha256"`
}

type ReplacementProviderDisagreement struct {
	Dimension            string   `json:"dimension"`
	SourceIDs            []string `json:"source_ids"`
	EvidenceSHA256       string   `json:"evidence_sha256"`
	ReviewEvidenceSHA256 string   `json:"review_evidence_sha256"`
}

func CanonicalizeReplacementProviderEvidenceBundle(bundle ReplacementProviderEvidenceBundle) (ReplacementProviderEvidenceBundle, error) {
	bundle.CandidateID = strings.TrimSpace(bundle.CandidateID)
	bundle.Assertions = append([]ReplacementProviderAssertion(nil), bundle.Assertions...)
	bundle.Disagreements = append([]ReplacementProviderDisagreement(nil), bundle.Disagreements...)
	for index := range bundle.Assertions {
		bundle.Assertions[index].Dimension = strings.TrimSpace(bundle.Assertions[index].Dimension)
		bundle.Assertions[index].SourceID = strings.TrimSpace(bundle.Assertions[index].SourceID)
		bundle.Assertions[index].State = strings.TrimSpace(bundle.Assertions[index].State)
	}
	for index := range bundle.Disagreements {
		bundle.Disagreements[index].Dimension = strings.TrimSpace(bundle.Disagreements[index].Dimension)
		bundle.Disagreements[index].SourceIDs = append([]string(nil), bundle.Disagreements[index].SourceIDs...)
		sort.Strings(bundle.Disagreements[index].SourceIDs)
	}
	sort.Slice(bundle.Assertions, func(i, j int) bool {
		if bundle.Assertions[i].Dimension != bundle.Assertions[j].Dimension {
			return bundle.Assertions[i].Dimension < bundle.Assertions[j].Dimension
		}
		return bundle.Assertions[i].SourceID < bundle.Assertions[j].SourceID
	})
	sort.Slice(bundle.Disagreements, func(i, j int) bool {
		if bundle.Disagreements[i].Dimension != bundle.Disagreements[j].Dimension {
			return bundle.Disagreements[i].Dimension < bundle.Disagreements[j].Dimension
		}
		return strings.Join(bundle.Disagreements[i].SourceIDs, "\x00") < strings.Join(bundle.Disagreements[j].SourceIDs, "\x00")
	})
	bundle.ReusableUntilUnix = 0
	bundle.BundleSHA256 = ""
	if err := validateReplacementProviderEvidenceCore(&bundle, true); err != nil {
		return ReplacementProviderEvidenceBundle{}, err
	}
	bundle.BundleSHA256 = replacementProviderEvidenceIdentity(bundle)
	return bundle, nil
}

func ValidateReplacementProviderEvidenceBundle(bundle ReplacementProviderEvidenceBundle) error {
	canonical := bundle
	if err := validateReplacementProviderEvidenceCore(&canonical, false); err != nil {
		return err
	}
	if !equalReplacementProviderAssertions(bundle.Assertions, canonical.Assertions) || !equalReplacementProviderDisagreements(bundle.Disagreements, canonical.Disagreements) {
		return fmt.Errorf("replacement provider evidence is not in canonical order")
	}
	if bundle.ReusableUntilUnix != canonical.ReusableUntilUnix {
		return fmt.Errorf("replacement provider evidence reuse window drift")
	}
	if !validUpperSHA256(bundle.BundleSHA256) || bundle.BundleSHA256 != replacementProviderEvidenceIdentity(bundle) {
		return fmt.Errorf("replacement provider evidence identity drift")
	}
	return nil
}

func validateReplacementProviderEvidenceCore(bundle *ReplacementProviderEvidenceBundle, canonicalizing bool) error {
	if bundle.SchemaVersion != ReplacementProviderEvidenceSchemaVersion {
		return fmt.Errorf("unexpected replacement provider evidence schema %q", bundle.SchemaVersion)
	}
	if !validCandidateID(bundle.CandidateID) || !validUpperSHA256(bundle.CandidateIdentitySHA256) {
		return fmt.Errorf("replacement provider evidence has invalid candidate identity")
	}
	if bundle.EvaluationUnix <= 0 {
		return fmt.Errorf("evaluation_unix must be positive")
	}
	if !bundle.ProposalOnly || bundle.AutomaticReplacementAuthorized || bundle.AutomaticDeletionAuthorized || bundle.FilesystemWriteAuthorized || bundle.NetworkCallsAuthorized || bundle.RuntimeSupervisorIntegration {
		return fmt.Errorf("replacement provider evidence opens a production safety boundary")
	}
	if len(bundle.Assertions) == 0 || len(bundle.Assertions) > maxReplacementProviderAssertions {
		return fmt.Errorf("replacement provider assertion count must be 1..%d", maxReplacementProviderAssertions)
	}
	if len(bundle.Disagreements) > maxReplacementProviderDisagreements {
		return fmt.Errorf("replacement provider disagreement count exceeds %d", maxReplacementProviderDisagreements)
	}

	dimensions := make(map[string]int, len(requiredReplacementProviderDimensions))
	trustedSources := make(map[string]string)
	usedSources := make(map[string]bool)
	previousDimension := ""
	previousSource := ""
	reusableUntil := int64(math.MaxInt64)
	for index, assertion := range bundle.Assertions {
		if !validFeatureKey(assertion.Dimension) || !containsSorted(requiredReplacementProviderDimensions, assertion.Dimension) {
			return fmt.Errorf("assertion %d has unsupported dimension %q", index, assertion.Dimension)
		}
		if !validFeatureKey(assertion.SourceID) {
			return fmt.Errorf("assertion %d has invalid source_id %q", index, assertion.SourceID)
		}
		if index > 0 && (assertion.Dimension < previousDimension || (assertion.Dimension == previousDimension && assertion.SourceID <= previousSource)) {
			return fmt.Errorf("replacement provider assertions must be strictly sorted and unique by dimension/source_id")
		}
		previousDimension = assertion.Dimension
		previousSource = assertion.SourceID
		if err := validateReplacementProviderAssertionState(assertion.Dimension, assertion.State); err != nil {
			return fmt.Errorf("source %q %s evidence: %w", assertion.SourceID, assertion.Dimension, err)
		}
		if assertion.ObservedUnix <= 0 || assertion.ObservedUnix > bundle.EvaluationUnix {
			return fmt.Errorf("source %q %s observed_unix must be positive and <= evaluation_unix", assertion.SourceID, assertion.Dimension)
		}
		if assertion.TTLSeconds <= 0 || assertion.TTLSeconds > maxProviderEvidenceTTLSeconds {
			return fmt.Errorf("source %q %s ttl_seconds must be 1..%d", assertion.SourceID, assertion.Dimension, maxProviderEvidenceTTLSeconds)
		}
		if assertion.ObservedUnix > math.MaxInt64-assertion.TTLSeconds {
			return fmt.Errorf("source %q %s evidence expiry overflows", assertion.SourceID, assertion.Dimension)
		}
		expires := assertion.ObservedUnix + assertion.TTLSeconds
		if bundle.EvaluationUnix > expires {
			return fmt.Errorf("source %q %s evidence is stale", assertion.SourceID, assertion.Dimension)
		}
		if expires < reusableUntil {
			reusableUntil = expires
		}
		if !validUpperSHA256(assertion.EvidenceSHA256) || !validUpperSHA256(assertion.ReviewEvidenceSHA256) {
			return fmt.Errorf("source %q %s evidence lacks reviewed identities", assertion.SourceID, assertion.Dimension)
		}
		dimensions[assertion.Dimension]++
		usedSources[assertion.SourceID] = true
		if assertion.Dimension == "trust" {
			trustedSources[assertion.SourceID] = assertion.State
		}
	}
	for _, dimension := range requiredReplacementProviderDimensions {
		if dimensions[dimension] == 0 {
			return fmt.Errorf("replacement provider evidence is missing required dimension %q", dimension)
		}
	}
	primaryTrusted := false
	for sourceID := range usedSources {
		trustState, ok := trustedSources[sourceID]
		if !ok {
			return fmt.Errorf("source %q lacks exact trust evidence", sourceID)
		}
		if trustState == "trusted_primary" {
			primaryTrusted = true
		}
	}
	if !primaryTrusted {
		return fmt.Errorf("replacement provider evidence lacks a trusted primary source")
	}
	if len(usedSources) > maxReplacementProviderSources {
		return fmt.Errorf("replacement provider evidence source count exceeds %d", maxReplacementProviderSources)
	}

	previousDisagreement := ""
	for index, disagreement := range bundle.Disagreements {
		if !validFeatureKey(disagreement.Dimension) || !containsSorted(requiredReplacementProviderDimensions, disagreement.Dimension) {
			return fmt.Errorf("disagreement %d has unsupported dimension %q", index, disagreement.Dimension)
		}
		if len(disagreement.SourceIDs) < 2 || len(disagreement.SourceIDs) > maxReplacementProviderSources {
			return fmt.Errorf("disagreement %d must bind 2..%d sources", index, maxReplacementProviderSources)
		}
		for sourceIndex, sourceID := range disagreement.SourceIDs {
			if !validFeatureKey(sourceID) || !usedSources[sourceID] {
				return fmt.Errorf("disagreement %d references unknown source %q", index, sourceID)
			}
			if sourceIndex > 0 && sourceID <= disagreement.SourceIDs[sourceIndex-1] {
				return fmt.Errorf("disagreement %d source_ids must be strictly sorted and unique", index)
			}
		}
		key := disagreement.Dimension + "\x00" + strings.Join(disagreement.SourceIDs, "\x00")
		if index > 0 && key <= previousDisagreement {
			return fmt.Errorf("replacement provider disagreements must be strictly sorted and unique")
		}
		previousDisagreement = key
		if !validUpperSHA256(disagreement.EvidenceSHA256) || !validUpperSHA256(disagreement.ReviewEvidenceSHA256) {
			return fmt.Errorf("disagreement %d lacks reviewed identities", index)
		}
	}
	if len(bundle.Disagreements) != 0 {
		return fmt.Errorf("replacement provider evidence contains unresolved disagreement")
	}
	if reusableUntil == math.MaxInt64 {
		return fmt.Errorf("replacement provider evidence has no reusable evidence window")
	}
	if canonicalizing {
		bundle.ReusableUntilUnix = reusableUntil
	} else if bundle.ReusableUntilUnix != reusableUntil {
		return fmt.Errorf("replacement provider evidence reuse window drift")
	}
	return nil
}

func validateReplacementProviderAssertionState(dimension, state string) error {
	switch dimension {
	case "trust":
		switch state {
		case "trusted_primary", "trusted_secondary":
			return nil
		default:
			return fmt.Errorf("provider trust state %q is unknown, untrusted, or revoked", state)
		}
	case "maintenance":
		switch state {
		case "maintained", "stable_legacy":
			return nil
		default:
			return fmt.Errorf("maintenance state %q is unknown or inadmissible", state)
		}
	case "release_channel":
		if state != "stable" {
			return fmt.Errorf("release channel %q is not stable", state)
		}
	case "provenance":
		switch state {
		case "origin_verified", "mirror_verified":
			return nil
		default:
			return fmt.Errorf("provenance state %q is insufficiently proven", state)
		}
	case "visibility":
		if state != "visible" {
			return fmt.Errorf("visibility state %q is hidden, removed, or unknown", state)
		}
	case "support":
		if state != "supported" {
			return fmt.Errorf("support state %q is unsupported or unknown", state)
		}
	default:
		return fmt.Errorf("unsupported evidence dimension %q", dimension)
	}
	return nil
}

func replacementProviderEvidenceIdentity(bundle ReplacementProviderEvidenceBundle) string {
	copyBundle := bundle
	copyBundle.BundleSHA256 = ""
	raw, _ := json.Marshal(copyBundle)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func equalReplacementProviderAssertions(a, b []ReplacementProviderAssertion) bool {
	if len(a) != len(b) {
		return false
	}
	for index := range a {
		if a[index] != b[index] {
			return false
		}
	}
	return true
}

func equalReplacementProviderDisagreements(a, b []ReplacementProviderDisagreement) bool {
	if len(a) != len(b) {
		return false
	}
	for index := range a {
		if a[index].Dimension != b[index].Dimension || a[index].EvidenceSHA256 != b[index].EvidenceSHA256 || a[index].ReviewEvidenceSHA256 != b[index].ReviewEvidenceSHA256 || !equalStrings(a[index].SourceIDs, b[index].SourceIDs) {
			return false
		}
	}
	return true
}
