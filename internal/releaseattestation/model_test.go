package releaseattestation

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
	"testing"
)

func TestDecodeContractRejectsDuplicateUnknownMissingAndAuthority(t *testing.T) {
	contract := testContract()
	raw, err := json.Marshal(contract)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := DecodeContract(raw); err != nil {
		t.Fatal(err)
	}
	duplicate := strings.Replace(string(raw), `{"schema_version":`, `{"Schema_Version":"duplicate","schema_version":`, 1)
	if _, err := DecodeContract([]byte(duplicate)); err == nil || !strings.Contains(err.Error(), "case-fold-equivalent") {
		t.Fatalf("duplicate key accepted: %v", err)
	}
	unknown := strings.Replace(string(raw), `{"schema_version":`, `{"unknown":false,"schema_version":`, 1)
	if _, err := DecodeContract([]byte(unknown)); err == nil {
		t.Fatal("unknown field accepted")
	}
	missing := strings.Replace(string(raw), `"scanner_name":"",`, "", 1)
	if _, err := DecodeContract([]byte(missing)); err == nil || !strings.Contains(err.Error(), "key cardinality") {
		t.Fatalf("missing nested key accepted: %v", err)
	}
	contract.PublicReleaseAuthorized = true
	raw, _ = json.Marshal(contract)
	if _, err := DecodeContract(raw); err == nil {
		t.Fatal("release authority accepted")
	}
}

func TestDecodeInventoryAndSPDXRequireExactCanonicalEvidence(t *testing.T) {
	inventory := testInventory()
	raw, _ := json.Marshal(inventory)
	if _, err := DecodeInventory(raw); err != nil {
		t.Fatal(err)
	}
	bad := strings.Replace(string(raw), `"license_status":"UNKNOWN"`, `"license_status":"KNOWN"`, 1)
	if _, err := DecodeInventory([]byte(bad)); err == nil {
		t.Fatal("fabricated archive license accepted")
	}

	sbom := testSPDX(inventory)
	raw, _ = json.Marshal(sbom)
	if _, err := DecodeSPDX(raw); err != nil {
		t.Fatal(err)
	}
	sbom.Packages[3].LicenseConcluded = "MIT"
	badRaw, _ := json.Marshal(sbom)
	if _, err := DecodeSPDX(badRaw); err == nil {
		t.Fatal("fabricated project license accepted")
	}
}

func TestDecodeReceiptRejectsSelfValidationAndMissingLane(t *testing.T) {
	receipt := Receipt{
		SchemaVersion: ReceiptSchema, Scope: Scope, DevelopmentOnly: true,
		Status:                   "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION",
		NonSelfValidatingReceipt: true, ImplementationValidationCompletedBeforeReceiptCreation: true,
		ReceiptContainingHeadRequiresIndependentRevalidation: true,
		PredecessorReceiptSHA256:                             "1D162B88AAB7AA8911FFD9038F66FE4334799933DFCD24B25334CA1EF52C5628",
		ImplementationFileSHA256:                             map[string]string{"a": strings.Repeat("B", 64), "b": strings.Repeat("B", 64), "c": strings.Repeat("B", 64), "d": strings.Repeat("B", 64), "e": strings.Repeat("B", 64), "f": strings.Repeat("B", 64), "g": strings.Repeat("B", 64)},
		ValidationLanes:                                      testValidationLanes(), SafetyBoundary: SafetyBoundary{},
		PublicReleaseBoundary: testContract().PublicReleaseBoundary,
	}
	raw, _ := json.Marshal(receipt)
	if _, err := DecodeReceipt(raw); err != nil {
		t.Fatal(err)
	}
	receipt.ReceiptCommitValidatesItself = true
	raw, _ = json.Marshal(receipt)
	if _, err := DecodeReceipt(raw); err == nil {
		t.Fatal("self-validating receipt accepted")
	}
}

func testValidationLanes() ValidationLanes {
	return ValidationLanes{
		CanonicalFormatting: "PASS", CleanTree: "PASS", CodeQLSARIF: "PASS",
		DeterministicActionInventory: "PASS", DeterministicArchiveInventory: "PASS", DeterministicGoModuleInventory: "PASS",
		DuplicateKeyRejection: "PASS", ExactContractTopLevelFields: "PASS", ExactHeadCheckout: "PASS",
		ExactInventoryFields: "PASS", ExactReceiptTopLevelFields: "PASS", ExactSafetyBoundary: "PASS",
		ExactSPDXFields: "PASS", ExactValidationLanes: "PASS", FullRepositoryRegressionWithoutReceiptTestSkips: "PASS",
		GoModVerify: "PASS", GoVet: "PASS", Legacy30005000ScaleContinuity: "PASS", PredecessorReceiptContinuity: "PASS",
		ReadOnlyHardwareValidation: "PASS", ReleaseQualificationStatus: ReleaseBlocked,
		ReproducibleWindowsRuntimeIdentity: "PASS", SchemeBIsolation: "PASS",
		SigningAndAttestationPolicyStatus: "REVIEW_REQUIRED_RELEASE_BLOCKED", StrictUnknownFieldRejection: "PASS",
		UnknownLicenseOrProvenanceFailsClosed: "PASS", UTF16SecretScan: "PASS", UTF8SecretScan: "PASS",
		VulnerabilityScannerStatus: "NOT_CONFIGURED_RELEASE_BLOCKED", WindowsRace: "DEFERRED_NO_GCC",
	}
}

func testContract() Contract {
	sha := strings.Repeat("A", 64)
	builds := []ArtifactBuild{
		{ArtifactID: "ModOpsEvent89AuthVerifier.exe", Package: "./cmd/modops-event89-auth-verifier", GOOS: "windows", GOARCH: "amd64", CGOEnabled: "0", BuildFlags: "-mod=readonly -trimpath -buildvcs=false -ldflags=-s -w -buildid=", SHA256: sha},
		{ArtifactID: "ModOpsReleaseAttestationBlockade.exe", Package: "./cmd/modops-release-attestation-blockade", GOOS: "windows", GOARCH: "amd64", CGOEnabled: "0", BuildFlags: "-mod=readonly -trimpath -buildvcs=false -ldflags=-s -w -buildid=", SHA256: sha},
		{ArtifactID: "ModOpsSupervisor.exe", Package: "./cmd/modops-supervisor", GOOS: "windows", GOARCH: "amd64", CGOEnabled: "0", BuildFlags: "-mod=readonly -trimpath -buildvcs=false -ldflags=-s -w -buildid=", SHA256: sha},
	}
	return Contract{
		SchemaVersion: ContractSchema, Scope: Scope, DevelopmentOnly: true, PlanningOnly: true, ReadOnly: true,
		CanonicalGapRegisterIssue: 120, GapItem: "DEPENDENCY_SBOM_LICENSE_ARTIFACT_ATTESTATION", Status: ReleaseBlocked,
		ReleaseQualificationBlocked: true, UnknownOrIncompatibleComponentsFailClosed: true,
		VulnerabilityGate: VulnerabilityGate{Status: "NOT_CONFIGURED_RELEASE_BLOCKED"},
		GoModulePolicy:    GoModulePolicy{Toolchain: "go1.26.5", ModuleInventorySource: "go.mod_and_go_list_m_all"},
		InventoryPath:     "config/post-event181-dependency-sbom-license-artifact-attestation-blockade-v1-inventory.json",
		SBOMPath:          "config/post-event181-dependency-sbom-license-artifact-attestation-blockade-v1-sbom.spdx.json",
		LegacyEvidence: []LegacyEvidence{
			{Path: "NOTICE.md", SHA256: "BF75EE5E476FAACFEB76DC0F35D3F1DA443F8ACDA64E7802870E2BA85D90DB47", Status: "LEGACY_NOTICE_NOT_PROJECT_LICENSE"},
			{Path: "PROVENANCE.json", SHA256: "102774FB442392BF8C5E31DD2CBCD10C21F0078ECEFC52222ACB60320DF65398", Status: "STALE_EVENT62_NOT_RELEASE_QUALIFYING"},
			{Path: "SBOM.spdx.json", SHA256: "CBF82EB79F22D7B5085A82F80BD327CF49FB55392C7A15A99C93772EC15969AF", Status: "STALE_EVENT62_NOT_RELEASE_QUALIFYING"},
		},
		ArtifactPolicy:                ArtifactPolicy{ReproducibleBuildRequired: true, Builds: builds, SigningPolicyStatus: "REVIEW_REQUIRED_RELEASE_BLOCKED"},
		DuplicateKeyRejectionRequired: true, StrictUnknownFieldRejectionRequired: true,
		ExactContractTopLevelFieldsRequired: true, ExactInventoryFieldsRequired: true, ExactSPDXFieldsRequired: true,
		ExactReceiptTopLevelFieldsRequired: true, ExactValidationLanesRequired: true, ExactSafetyBoundaryRequired: true,
		FullRepositoryRegressionRequired: true, GoModVerifyRequired: true, GoVetRequired: true,
		UTF8SecretScanRequired: true, UTF16SecretScanRequired: true,
		ReproducibleWindowsRuntimeIdentityRequired: true, ReadOnlyHardwareValidationRequired: true,
		SelfHostedCodeQLSARIFRequired: true, ReceiptOnlyChildRequired: true, ReceiptHeadRevalidationRequired: true,
		PredecessorReceiptPath:   "config/post-event181-coverage-static-analysis-baseline-v1-validation-receipt.json",
		PredecessorReceiptSHA256: "1D162B88AAB7AA8911FFD9038F66FE4334799933DFCD24B25334CA1EF52C5628",
		WorkflowPath:             "workflow", CommandPath: "command", SourcePath: "source", UnitTestPath: "unit", GovernanceTestPath: "governance",
		BoundFileSHA256:       map[string]string{"a": sha, "b": sha, "c": sha, "d": sha, "e": sha, "f": sha, "g": sha},
		PublicReleaseBoundary: PublicReleaseBoundary{CleanExportWithoutInheritedGitHistoryRequiredBeforeFuturePublicSnapshot: true, PrivacyOrSecretFindingFailsClosed: true, RequiredPrivacyCheck: "scripts/check_public_privacy.py"},
	}
}

func testInventory() Inventory {
	actions := []ActionDependency{
		{Repository: "actions/checkout", Ref: strings.Repeat("1", 40), LicensePath: "LICENSE", LicenseBlobSHA: strings.Repeat("2", 40), LicenseContentSHA256: strings.Repeat("A", 64), LicenseSPDX: "MIT", WorkflowCount: 1, UsageCount: 1},
		{Repository: "actions/setup-go", Ref: strings.Repeat("3", 40), LicensePath: "LICENSE", LicenseBlobSHA: strings.Repeat("4", 40), LicenseContentSHA256: strings.Repeat("B", 64), LicenseSPDX: "MIT", WorkflowCount: 1, UsageCount: 1},
		{Repository: "github/codeql-action", Ref: strings.Repeat("5", 40), LicensePath: "LICENSE", LicenseBlobSHA: strings.Repeat("6", 40), LicenseContentSHA256: strings.Repeat("C", 64), LicenseSPDX: "MIT", WorkflowCount: 1, UsageCount: 1},
	}
	archives := make([]ArchiveDependency, 35)
	for i := range archives {
		content := sha256.Sum256([]byte(fmt.Sprintf("archive-%02d", i%32)))
		archives[i] = ArchiveDependency{Path: fmt.Sprintf("fixtures/%02d.zip", i), Size: int64(i + 1), SHA256: strings.ToUpper(hex.EncodeToString(content[:])), LicenseStatus: "UNKNOWN", ProvenanceStatus: "LEGACY_FIXTURE_NOT_RELEASE_QUALIFIED"}
	}
	return Inventory{
		SchemaVersion: InventorySchema, Scope: Scope, Status: ReleaseBlocked,
		SourcePredecessorReceipt: "cd25a355f9269d8e10cc61537cf723255bd6d464",
		GoModules:                []GoModule{{Path: "skyrimmodops/supervisor", Main: true, Direct: true, LicenseStatus: "UNKNOWN_NO_ROOT_LICENSE", LicenseSPDX: "NOASSERTION"}},
		Actions:                  actions, Archives: archives, TrackedArchiveCount: 35, UniqueArchiveContentCount: 32,
		UnknownLicenseCount: 36, UnknownProvenanceCount: 35,
	}
}

func testSPDX(inventory Inventory) SPDXDocument {
	packages := []SPDXPackage{
		{Name: "GitHub Action actions/checkout", SPDXID: "SPDXRef-Package-Action-Checkout", VersionInfo: inventory.Actions[0].Ref, DownloadLocation: "https://github.com/actions/checkout", LicenseConcluded: "MIT", LicenseDeclared: "MIT", CopyrightText: "NOASSERTION"},
		{Name: "GitHub Action github/codeql-action", SPDXID: "SPDXRef-Package-Action-CodeQL", VersionInfo: inventory.Actions[2].Ref, DownloadLocation: "https://github.com/github/codeql-action", LicenseConcluded: "MIT", LicenseDeclared: "MIT", CopyrightText: "NOASSERTION"},
		{Name: "GitHub Action actions/setup-go", SPDXID: "SPDXRef-Package-Action-Setup-Go", VersionInfo: inventory.Actions[1].Ref, DownloadLocation: "https://github.com/actions/setup-go", LicenseConcluded: "MIT", LicenseDeclared: "MIT", CopyrightText: "NOASSERTION"},
		{Name: "Skyrim-ModOps", SPDXID: "SPDXRef-Package-Skyrim-ModOps", VersionInfo: "post-event181", DownloadLocation: "NOASSERTION", LicenseConcluded: "NOASSERTION", LicenseDeclared: "NOASSERTION", CopyrightText: "NOASSERTION"},
	}
	files := make([]SPDXFile, len(inventory.Archives))
	for i, archive := range inventory.Archives {
		files[i] = SPDXFile{FileName: archive.Path, SPDXID: fmt.Sprintf("SPDXRef-File-%02d", i), Checksums: []SPDXChecksum{{Algorithm: "SHA256", ChecksumValue: archive.SHA256}}, LicenseConcluded: "NOASSERTION", CopyrightText: "NOASSERTION"}
	}
	relationships := []SPDXRelationship{
		{SPDXElementID: "SPDXRef-DOCUMENT", RelationshipType: "DESCRIBES", RelatedSPDXElement: "SPDXRef-Package-Skyrim-ModOps"},
		{SPDXElementID: "SPDXRef-Package-Skyrim-ModOps", RelationshipType: "DEPENDS_ON", RelatedSPDXElement: "SPDXRef-Package-Action-Checkout"},
		{SPDXElementID: "SPDXRef-Package-Skyrim-ModOps", RelationshipType: "DEPENDS_ON", RelatedSPDXElement: "SPDXRef-Package-Action-CodeQL"},
		{SPDXElementID: "SPDXRef-Package-Skyrim-ModOps", RelationshipType: "DEPENDS_ON", RelatedSPDXElement: "SPDXRef-Package-Action-Setup-Go"},
	}
	for _, file := range files {
		relationships = append(relationships, SPDXRelationship{SPDXElementID: "SPDXRef-DOCUMENT", RelationshipType: "CONTAINS", RelatedSPDXElement: file.SPDXID})
	}
	return SPDXDocument{
		SPDXVersion: "SPDX-2.3", DataLicense: "CC0-1.0", SPDXID: "SPDXRef-DOCUMENT",
		Name:              "Skyrim-ModOps post-Event181 release blockade inventory",
		DocumentNamespace: "https://github.com/always7895/Skyrim-ModOps/spdx/post-event181-release-blockade-v1",
		CreationInfo:      SPDXCreationInfo{Created: "2026-08-30T00:00:00Z", Creators: []string{"Tool: Skyrim-ModOps deterministic release blockade verifier"}},
		DocumentDescribes: []string{"SPDXRef-Package-Skyrim-ModOps"}, Packages: packages, Files: files, Relationships: relationships,
	}
}
