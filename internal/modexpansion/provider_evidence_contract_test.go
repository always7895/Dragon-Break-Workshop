package modexpansion

import (
	"crypto/sha1"
	"encoding/hex"
	"fmt"
	"os"
	"path/filepath"
	"testing"
)

type replacementProviderEvidenceContract struct {
	SchemaVersion               string                             `json:"schema_version"`
	Event                       int                                `json:"event"`
	DevelopmentOnly             bool                               `json:"development_only"`
	EvidenceBundleSchemaVersion string                             `json:"evidence_bundle_schema_version"`
	RequiredDimensions          []string                           `json:"required_dimensions"`
	AssertionCeiling            int                                `json:"assertion_ceiling"`
	SourceCeiling               int                                `json:"source_ceiling"`
	DisagreementCeiling         int                                `json:"disagreement_ceiling"`
	RequiredTests               []string                           `json:"required_tests"`
	BoundFiles                  map[string]replacementProviderFile `json:"bound_files"`
	SafetyBoundary              map[string]bool                    `json:"safety_boundary"`
}

type replacementProviderFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

func TestReplacementProviderEvidenceContractBindsExactSubgateBytes(t *testing.T) {
	root := filepath.Join("..", "..")
	contractPath := filepath.Join(root, "config", "event142-replacement-provider-evidence-contract.json")
	contract, err := ReadStrictJSONFile[replacementProviderEvidenceContract](contractPath)
	if err != nil {
		t.Fatalf("read replacement provider evidence contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event142-replacement-provider-evidence-contract.v1" || contract.Event != 142 || !contract.DevelopmentOnly {
		t.Fatalf("unexpected replacement provider evidence contract identity")
	}
	if contract.EvidenceBundleSchemaVersion != ReplacementProviderEvidenceSchemaVersion {
		t.Fatalf("replacement provider evidence schema binding drift")
	}
	if !equalStrings(contract.RequiredDimensions, requiredReplacementProviderDimensions) {
		t.Fatalf("replacement provider evidence required dimensions drift")
	}
	if contract.AssertionCeiling != maxReplacementProviderAssertions || contract.SourceCeiling != maxReplacementProviderSources || contract.DisagreementCeiling != maxReplacementProviderDisagreements {
		t.Fatalf("replacement provider evidence boundedness drift")
	}

	expectedTests := []string{
		"TestReplacementProviderEvidenceAcceptsCompleteReviewedEvidence",
		"TestReplacementProviderEvidenceContractBindsExactSubgateBytes",
		"TestReplacementProviderEvidenceIsDeterministicAcrossInputOrder",
		"TestReplacementProviderEvidenceRejectsHiddenProvider",
		"TestReplacementProviderEvidenceRejectsInsufficientProvenance",
		"TestReplacementProviderEvidenceRejectsMissingDimension",
		"TestReplacementProviderEvidenceRejectsReuseWindowDrift",
		"TestReplacementProviderEvidenceRejectsSourceWithoutTrustEvidence",
		"TestReplacementProviderEvidenceRejectsStaleEvidence",
		"TestReplacementProviderEvidenceRejectsUnknownOrRevokedTrust",
		"TestReplacementProviderEvidenceRejectsUnresolvedDisagreement",
		"TestReplacementProviderEvidenceRejectsUnstableReleaseChannel",
		"TestReplacementProviderEvidenceRejectsUnsupportedProvider",
	}
	if !equalStrings(contract.RequiredTests, expectedTests) {
		t.Fatalf("replacement provider evidence required test set drift")
	}

	expectedPaths := []string{
		"config/event142-replacement-provider-evidence-policy.json",
		"internal/modexpansion/io.go",
		"internal/modexpansion/provider_evidence.go",
		"internal/modexpansion/provider_evidence_contract_test.go",
		"internal/modexpansion/provider_evidence_test.go",
	}
	if len(contract.BoundFiles) != len(expectedPaths) {
		t.Fatalf("replacement provider evidence bound file count drift")
	}
	for _, path := range expectedPaths {
		binding, ok := contract.BoundFiles[path]
		if !ok {
			t.Fatalf("replacement provider evidence contract missing binding for %s", path)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
		if err != nil {
			t.Fatalf("read bound file %s: %v", path, err)
		}
		if got := gitBlobSHA(data); got != binding.GitBlobSHA {
			t.Fatalf("replacement provider evidence bound blob mismatch for %s", path)
		}
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("replacement provider evidence safety boundary opened: %s", name)
		}
	}
}

func gitBlobSHA(data []byte) string {
	h := sha1.New()
	_, _ = h.Write([]byte(fmt.Sprintf("blob %d\x00", len(data))))
	_, _ = h.Write(data)
	return hex.EncodeToString(h.Sum(nil))
}
