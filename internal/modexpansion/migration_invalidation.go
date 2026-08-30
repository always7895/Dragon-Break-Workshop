package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
)

const (
	ReplacementInvalidationGraphSchemaVersion = "modops.event142-replacement-invalidation-graph.v1"
	maxMigrationInvalidationArtifacts         = 25000
)

type ReplacementInvalidationGraph struct {
	SchemaVersion                  string                       `json:"schema_version"`
	MigrationBundleSHA256          string                       `json:"migration_bundle_sha256"`
	SourceAffectedArtifactSHA256s  []string                     `json:"source_affected_artifact_sha256s"`
	Entries                        []MigrationInvalidationEntry `json:"entries"`
	GraphSHA256                    string                       `json:"graph_sha256"`
	ProposalOnly                   bool                         `json:"proposal_only"`
	AutomaticReplacementAuthorized bool                         `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized    bool                         `json:"automatic_deletion_authorized"`
	InstallationAuthorized         bool                         `json:"installation_authorized"`
	FormalProfileWriteAuthorized   bool                         `json:"formal_profile_write_authorized"`
	ModActivationAuthorized        bool                         `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized        bool                         `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized       bool                         `json:"load_order_apply_authorized"`
	PatchGenerationAuthorized      bool                         `json:"patch_generation_authorized"`
	FilesystemWriteAuthorized      bool                         `json:"filesystem_write_authorized"`
	NetworkCallsAuthorized         bool                         `json:"network_calls_authorized"`
	RuntimeSupervisorIntegration   bool                         `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation       bool                         `json:"cloud_automatic_invocation"`
}

type MigrationInvalidationEntry struct {
	ArtifactSHA256 string `json:"artifact_sha256"`
	Class          string `json:"class"`
	Disposition    string `json:"disposition"`
	EvidenceSHA256 string `json:"evidence_sha256"`
}

func CanonicalizeReplacementInvalidationGraph(graph ReplacementInvalidationGraph, bundle ReplacementMigrationBundle) (ReplacementInvalidationGraph, error) {
	graph.SourceAffectedArtifactSHA256s = append([]string(nil), graph.SourceAffectedArtifactSHA256s...)
	graph.Entries = append([]MigrationInvalidationEntry(nil), graph.Entries...)
	sort.Strings(graph.SourceAffectedArtifactSHA256s)
	sort.Slice(graph.Entries, func(i, j int) bool {
		return graph.Entries[i].ArtifactSHA256 < graph.Entries[j].ArtifactSHA256
	})
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)
	if err := ValidateReplacementInvalidationGraph(graph, bundle); err != nil {
		return ReplacementInvalidationGraph{}, err
	}
	return graph, nil
}

func ValidateReplacementInvalidationGraph(graph ReplacementInvalidationGraph, bundle ReplacementMigrationBundle) error {
	if graph.SchemaVersion != ReplacementInvalidationGraphSchemaVersion {
		return fmt.Errorf("unexpected replacement invalidation graph schema %q", graph.SchemaVersion)
	}
	if err := ValidateReplacementMigrationBundle(bundle); err != nil {
		return fmt.Errorf("replacement migration bundle: %w", err)
	}
	if graph.MigrationBundleSHA256 != bundle.BundleSHA256 || !validUpperSHA256(graph.MigrationBundleSHA256) {
		return fmt.Errorf("replacement invalidation graph is not bound to the exact migration bundle")
	}
	if !graph.ProposalOnly || graph.AutomaticReplacementAuthorized || graph.AutomaticDeletionAuthorized || graph.InstallationAuthorized || graph.FormalProfileWriteAuthorized || graph.ModActivationAuthorized || graph.LOOTExecutionAuthorized || graph.LoadOrderApplyAuthorized || graph.PatchGenerationAuthorized || graph.FilesystemWriteAuthorized || graph.NetworkCallsAuthorized || graph.RuntimeSupervisorIntegration || graph.CloudAutomaticInvocation {
		return fmt.Errorf("replacement invalidation graph opens a production safety boundary")
	}
	if len(graph.SourceAffectedArtifactSHA256s) > maxMigrationInvalidationArtifacts {
		return fmt.Errorf("source affected artifact count exceeds %d", maxMigrationInvalidationArtifacts)
	}
	if len(graph.Entries) != len(graph.SourceAffectedArtifactSHA256s) {
		return fmt.Errorf("invalidation artifact coverage mismatch: have %d entries for %d affected artifacts", len(graph.Entries), len(graph.SourceAffectedArtifactSHA256s))
	}

	classSummary := make(map[string]string, len(bundle.InvalidationClasses))
	for _, item := range bundle.InvalidationClasses {
		classSummary[item.Class] = item.Disposition
	}
	classCounts := make(map[string]int, len(requiredMigrationInvalidationClasses))
	previousArtifact := ""
	for index, artifactSHA := range graph.SourceAffectedArtifactSHA256s {
		if !validUpperSHA256(artifactSHA) || (index > 0 && artifactSHA <= previousArtifact) {
			return fmt.Errorf("source affected artifact identities must be strictly sorted and unique SHA-256 values")
		}
		previousArtifact = artifactSHA
		entry := graph.Entries[index]
		if entry.ArtifactSHA256 != artifactSHA {
			return fmt.Errorf("invalidation entry does not exactly cover affected artifact %q", artifactSHA)
		}
		if _, ok := classSummary[entry.Class]; !ok {
			return fmt.Errorf("invalidation entry %q has unsupported class %q", artifactSHA, entry.Class)
		}
		if entry.Disposition == "not_applicable" || !supportedInvalidationDisposition(entry.Disposition) {
			return fmt.Errorf("affected artifact %q has invalid concrete disposition %q", artifactSHA, entry.Disposition)
		}
		if entry.Disposition != classSummary[entry.Class] {
			return fmt.Errorf("affected artifact %q disposition %q does not match class %q summary %q", artifactSHA, entry.Disposition, entry.Class, classSummary[entry.Class])
		}
		if !validUpperSHA256(entry.EvidenceSHA256) {
			return fmt.Errorf("affected artifact %q has invalid evidence identity", artifactSHA)
		}
		classCounts[entry.Class]++
	}
	for _, class := range requiredMigrationInvalidationClasses {
		disposition := classSummary[class]
		if classCounts[class] == 0 && disposition != "not_applicable" {
			return fmt.Errorf("invalidation class %q has no affected artifacts and must be not_applicable", class)
		}
		if classCounts[class] > 0 && disposition == "not_applicable" {
			return fmt.Errorf("invalidation class %q has affected artifacts and may not be not_applicable", class)
		}
	}
	if !validUpperSHA256(graph.GraphSHA256) || graph.GraphSHA256 != replacementInvalidationGraphIdentity(graph) {
		return fmt.Errorf("replacement invalidation graph identity drift")
	}
	return nil
}

func replacementInvalidationGraphIdentity(graph ReplacementInvalidationGraph) string {
	graph.GraphSHA256 = ""
	raw, _ := json.Marshal(graph)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
