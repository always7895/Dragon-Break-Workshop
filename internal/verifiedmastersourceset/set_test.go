package verifiedmastersourceset

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
	"skyrimmodops/supervisor/internal/externalmasterrequirements"
	"skyrimmodops/supervisor/internal/externalmastersourceverify"
	"skyrimmodops/supervisor/internal/transitivemasterrequirements"
	"skyrimmodops/supervisor/internal/transitivemastersourceverify"
)

func TestBuildVerifiedMasterSourceSet(t *testing.T) {
	externalBytes, frontierBytes, transitiveBytes := fixture(t)
	doc, err := Build(externalBytes, frontierBytes, transitiveBytes, Options{MaxVerifiedMasters: 16, MaxMasterReferences: 64, MaxTotalVerifiedBytes: 1 << 20})
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if doc.VerifiedMasterCount != 2 || doc.DirectExternalMasterCount != 1 || doc.TransitiveExternalMasterCount != 1 {
		t.Fatalf("unexpected verified counts: %+v", doc)
	}
	if doc.PlatformMasterCount != 2 || doc.MasterReferenceCount != 4 || doc.VerifiedSourceBytes != 30 {
		t.Fatalf("unexpected aggregate counts: %+v", doc)
	}
	if !doc.ExactSourceChainRevalidated || !doc.FrontierDispositionCoverageRevalidated || !doc.StagedSourceBytesVerified || !doc.DependencySetAdmissible {
		t.Fatalf("expected closed verified source set: %+v", doc)
	}
	if doc.ExternalMasterResolutionAuthorized || doc.FilesystemReadsMade || doc.FilesystemWritesMade || doc.LoadOrderPlanning || doc.Installation || doc.ProductionScopeIncluded {
		t.Fatalf("production boundary opened: %+v", doc)
	}
	encoded, err := json.Marshal(doc)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), `staging_root`) || strings.Contains(string(encoded), `destination_root`) {
		t.Fatalf("serialized local root field: %s", encoded)
	}
}

func TestBuildRejectsFrontierCoverageDrift(t *testing.T) {
	externalBytes, frontierBytes, transitiveBytes := fixture(t)
	var frontier externalmasterdependencyfrontier.Document
	if err := json.Unmarshal(frontierBytes, &frontier); err != nil {
		t.Fatal(err)
	}
	frontier.TransitiveFrontier[0].ReferencedBy = []string{"Wrong.esp"}
	frontier.TransitiveFrontier[0].ReferenceCount = 1
	frontierBytes, _ = json.Marshal(frontier)
	_, err := Build(externalBytes, frontierBytes, transitiveBytes, Options{MaxVerifiedMasters: 16, MaxMasterReferences: 64, MaxTotalVerifiedBytes: 1 << 20})
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
}

func TestBuildRejectsFrontierNodeTopologyDrift(t *testing.T) {
	externalBytes, frontierBytes, transitiveBytes := fixture(t)
	var frontier externalmasterdependencyfrontier.Document
	if err := json.Unmarshal(frontierBytes, &frontier); err != nil {
		t.Fatal(err)
	}
	frontier.ExternalMasters[0].Dependencies[0].Name = "Ghost.esm"
	frontierBytes, _ = json.Marshal(frontier)
	_, err := Build(externalBytes, frontierBytes, transitiveBytes, Options{MaxVerifiedMasters: 16, MaxMasterReferences: 64, MaxTotalVerifiedBytes: 1 << 20})
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
}

func TestBuildRejectsExternalReferenceAggregateDrift(t *testing.T) {
	externalBytes, frontierBytes, transitiveBytes := fixture(t)
	var external externalmastersourceverify.Document
	var frontier externalmasterdependencyfrontier.Document
	var transitive transitivemastersourceverify.Document
	if err := json.Unmarshal(externalBytes, &external); err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(frontierBytes, &frontier); err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(transitiveBytes, &transitive); err != nil {
		t.Fatal(err)
	}
	external.ExternalMasterReferenceCount++
	externalBytes, _ = json.Marshal(external)
	frontier.SourceVerificationDocumentSHA256 = sha256Upper(externalBytes)
	frontier.ExternalMasterDependencyFrontierSHA256 = dependencyFrontierSHA256(frontier.SourceVerificationDocumentSHA256, frontier.SourceExternalMasterVerificationSHA256, frontier.ExternalMasters, frontier.TransitiveFrontier)
	frontierBytes, _ = json.Marshal(frontier)
	transitive.SourceExternalMasterDependencyFrontierSHA256 = frontier.ExternalMasterDependencyFrontierSHA256
	transitiveBytes, _ = json.Marshal(transitive)
	_, err := Build(externalBytes, frontierBytes, transitiveBytes, Options{MaxVerifiedMasters: 16, MaxMasterReferences: 64, MaxTotalVerifiedBytes: 1 << 20})
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
}

func TestBuildRejectsDuplicateSourceIdentity(t *testing.T) {
	externalBytes, frontierBytes, transitiveBytes := fixture(t)
	var transitive transitivemastersourceverify.Document
	if err := json.Unmarshal(transitiveBytes, &transitive); err != nil {
		t.Fatal(err)
	}
	transitive.VerifiedExternalMasters[0].ArtifactKey = strings.Repeat("A", 64)
	transitive.VerifiedExternalMasters[0].RelativePath = "direct/Direct.esm"
	transitive.TransitiveMasterSourceVerificationSHA256 = transitiveVerificationSHA256(transitive)
	transitiveBytes, _ = json.Marshal(transitive)
	_, err := Build(externalBytes, frontierBytes, transitiveBytes, Options{MaxVerifiedMasters: 16, MaxMasterReferences: 64, MaxTotalVerifiedBytes: 1 << 20})
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
}

func TestBuildRejectsCombinedReferenceCeiling(t *testing.T) {
	externalBytes, frontierBytes, transitiveBytes := fixture(t)
	_, err := Build(externalBytes, frontierBytes, transitiveBytes, Options{MaxVerifiedMasters: 16, MaxMasterReferences: 3, MaxTotalVerifiedBytes: 1 << 20})
	if !errors.Is(err, ErrVerificationLimit) {
		t.Fatalf("expected ErrVerificationLimit, got %v", err)
	}
}

func TestBuildRejectsVerifiedByteCountDrift(t *testing.T) {
	externalBytes, frontierBytes, transitiveBytes := fixture(t)
	var transitive transitivemastersourceverify.Document
	if err := json.Unmarshal(transitiveBytes, &transitive); err != nil {
		t.Fatal(err)
	}
	transitive.VerifiedSourceBytes++
	transitiveBytes, _ = json.Marshal(transitive)
	_, err := Build(externalBytes, frontierBytes, transitiveBytes, Options{MaxVerifiedMasters: 16, MaxMasterReferences: 64, MaxTotalVerifiedBytes: 1 << 20})
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
}

func TestBuildRejectsWindowsUnsafeMasterName(t *testing.T) {
	externalBytes, frontierBytes, transitiveBytes := fixture(t)
	var transitive transitivemastersourceverify.Document
	if err := json.Unmarshal(transitiveBytes, &transitive); err != nil {
		t.Fatal(err)
	}
	transitive.VerifiedExternalMasters[0].MasterName = "Bad?.esm"
	transitive.VerifiedExternalMasters[0].RelativePath = "transitive/Bad?.esm"
	transitive.TransitiveMasterSourceVerificationSHA256 = transitiveVerificationSHA256(transitive)
	transitiveBytes, _ = json.Marshal(transitive)
	_, err := Build(externalBytes, frontierBytes, transitiveBytes, Options{MaxVerifiedMasters: 16, MaxMasterReferences: 64, MaxTotalVerifiedBytes: 1 << 20})
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
}

func TestBuildRejectsReservedWindowsSourceComponent(t *testing.T) {
	externalBytes, frontierBytes, transitiveBytes := fixture(t)
	var transitive transitivemastersourceverify.Document
	if err := json.Unmarshal(transitiveBytes, &transitive); err != nil {
		t.Fatal(err)
	}
	transitive.VerifiedExternalMasters[0].RelativePath = "CON/Transitive.esm"
	transitive.TransitiveMasterSourceVerificationSHA256 = transitiveVerificationSHA256(transitive)
	transitiveBytes, _ = json.Marshal(transitive)
	_, err := Build(externalBytes, frontierBytes, transitiveBytes, Options{MaxVerifiedMasters: 16, MaxMasterReferences: 64, MaxTotalVerifiedBytes: 1 << 20})
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("expected ErrSourceIdentity, got %v", err)
	}
}

func fixture(t *testing.T) ([]byte, []byte, []byte) {
	t.Helper()
	external := externalmastersourceverify.Document{
		SchemaVersion: externalmastersourceverify.SchemaVersion,
		Provider:      "nexusmods", GameDomain: "skyrimspecialedition", DestinationID: "modops-dev-0123456789abcdef0123456789abcdef",
		SourceBindingDocumentSHA256: sha('1'), SourceExternalMasterSourceBindingSHA256: sha('2'), SourceExternalMasterRequirementsSHA256: sha('3'), SourcePluginDependencySurfaceSHA256: sha('4'),
		PlatformRequirements:        []externalmasterrequirements.MasterRequirement{{Name: "Skyrim.esm", ReferencedBy: []string{"Root.esp"}, ReferenceCount: 1}},
		VerifiedExternalMasters:     []externalmastersourceverify.VerifiedSource{{MasterName: "Direct.esm", ReferencedBy: []string{"Root.esp"}, ReferenceCount: 1, CandidateID: "candidate-direct", ArtifactKey: sha('A'), RelativePath: "direct/Direct.esm", SizeBytes: 10, SHA256: sha('B'), SourceBytesVerified: true}},
		ExpectedPlatformMasterCount: 1, ExpectedExternalMasterCount: 1, VerifiedExternalMasterCount: 1, ExternalMasterReferenceCount: 2, VerifiedSourceBytes: 10,
		ExactBoundSourceCoverageVerified: true, StagedSourceBytesVerified: true, SourcePathResolutionValidated: true, SourceSymlinksAndSpecialFilesRejected: true, DependencySetAdmissible: true,
		ReadOnlyVerification: true, FilesystemReadsMade: true, DevelopmentOnly: true,
	}
	external.ExternalMasterSourceVerificationSHA256 = externalVerificationSHA256(external)
	externalBytes, err := json.Marshal(external)
	if err != nil {
		t.Fatal(err)
	}

	frontier := externalmasterdependencyfrontier.Document{
		SchemaVersion: externalmasterdependencyfrontier.SchemaVersion, Provider: external.Provider, GameDomain: external.GameDomain, DestinationID: external.DestinationID,
		SourceVerificationDocumentSHA256: sha256Upper(externalBytes), SourceExternalMasterVerificationSHA256: external.ExternalMasterSourceVerificationSHA256,
		SourceExternalMasterRequirementsSHA256: external.SourceExternalMasterRequirementsSHA256, SourcePluginDependencySurfaceSHA256: external.SourcePluginDependencySurfaceSHA256,
		ExternalMasters: []externalmasterdependencyfrontier.ExternalMasterNode{{
			MasterName: "Direct.esm", CandidateID: "candidate-direct", ArtifactKey: sha('A'), RelativePath: "direct/Direct.esm", SizeBytes: 10, SHA256: sha('B'),
			Dependencies: []externalmasterdependencyfrontier.DependencyRef{{Name: "Transitive.esm", Class: externalmasterdependencyfrontier.DependencyUnresolved}, {Name: "Update.esm", Class: externalmasterdependencyfrontier.DependencyUnresolved}}, DependencyCount: 2,
		}},
		TransitiveFrontier:          []externalmasterdependencyfrontier.FrontierRequirement{{Name: "Transitive.esm", ReferencedBy: []string{"Direct.esm"}, ReferenceCount: 1}, {Name: "Update.esm", ReferencedBy: []string{"Direct.esm"}, ReferenceCount: 1}},
		VerifiedExternalMasterCount: 1, ParsedExternalMasterBytes: 10, TotalMasterReferenceCount: 2, PlatformMasterReferenceCount: 0, VerifiedExternalReferenceCount: 0, UnresolvedTransitiveReferenceCount: 2, TransitiveFrontierMasterCount: 2,
		ExactVerifiedSourceCoverageRechecked: true, SourceFileIdentityRechecked: true, TES4HeadersParsed: true, MasterReferencesInventoried: true, DependencyNamesUnambiguous: true, ExternalDependencyGraphAcyclic: true,
		ReadOnlyAudit: true, FilesystemReadsMade: true, DevelopmentOnly: true,
	}
	frontier.ExternalMasterDependencyFrontierSHA256 = dependencyFrontierSHA256(frontier.SourceVerificationDocumentSHA256, frontier.SourceExternalMasterVerificationSHA256, frontier.ExternalMasters, frontier.TransitiveFrontier)
	frontierBytes, err := json.Marshal(frontier)
	if err != nil {
		t.Fatal(err)
	}

	transitive := transitivemastersourceverify.Document{
		SchemaVersion: transitivemastersourceverify.SchemaVersion, Provider: external.Provider, GameDomain: external.GameDomain, DestinationID: external.DestinationID,
		SourceBindingDocumentSHA256: sha('5'), SourceTransitiveMasterSourceBindingSHA256: sha('6'), SourceTransitiveMasterRequirementsSHA256: sha('7'), SourceTransitiveMasterDispositionSHA256: sha('8'),
		SourceExternalMasterDependencyFrontierSHA256: frontier.ExternalMasterDependencyFrontierSHA256, SourceExternalMasterRequirementsSHA256: external.SourceExternalMasterRequirementsSHA256, SourcePluginDependencySurfaceSHA256: external.SourcePluginDependencySurfaceSHA256,
		PlatformRequirements:          []transitivemasterrequirements.MasterRequirement{{Name: "Update.esm", ReferencedBy: []string{"Direct.esm"}, ReferenceCount: 1}},
		VerifiedExternalMasters:       []transitivemastersourceverify.VerifiedSource{{MasterName: "Transitive.esm", ReferencedBy: []string{"Direct.esm"}, ReferenceCount: 1, CandidateID: "candidate-transitive", ArtifactKey: sha('D'), RelativePath: "transitive/Transitive.esm", SizeBytes: 20, SHA256: sha('E'), SourceBytesVerified: true}},
		DistinctTransitiveMasterCount: 2, ExpectedPlatformMasterCount: 1, ExpectedExternalMasterCount: 1, VerifiedExternalMasterCount: 1, TransitiveMasterReferenceCount: 2, VerifiedSourceBytes: 20,
		ExactBoundSourceCoverageVerified: true, StagedSourceBytesVerified: true, SourcePathResolutionValidated: true, SourceSymlinksAndSpecialFilesRejected: true, DependencySetAdmissible: true,
		ReadOnlyVerification: true, FilesystemReadsMade: true, DevelopmentOnly: true,
	}
	transitive.TransitiveMasterSourceVerificationSHA256 = transitiveVerificationSHA256(transitive)
	transitiveBytes, err := json.Marshal(transitive)
	if err != nil {
		t.Fatal(err)
	}
	return externalBytes, frontierBytes, transitiveBytes
}

func sha(ch byte) string { return strings.Repeat(string(ch), 64) }
