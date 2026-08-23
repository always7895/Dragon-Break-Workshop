package capabilityattestation

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestBuildFromRawSatisfiedAndCompleteBlockers(t *testing.T) {
	indexRaw := fixtureEvent134(t)
	input := InputDocument{
		SchemaVersion: InputSchemaVersion,
		Observations: []Observation{
			{ID: "addresslib-observation", Kind: KindAddressLibrary, Version: "11.0.0", Architecture: ArchitectureNotApplicable, RuntimeChannel: RuntimeAE16, Capabilities: []string{"address_library.database"}, EvidenceWorkProductID: "wp-addresslib", EvidenceContentSHA256: hashOf("addresslib")},
			{ID: "game-observation", Kind: KindGameRuntime, Version: "1.6.1170.0", Architecture: ArchitectureX8664, RuntimeChannel: RuntimeAE16, Capabilities: []string{"game.runtime"}, EvidenceWorkProductID: "wp-game", EvidenceContentSHA256: hashOf("game")},
			{ID: "skse-observation", Kind: KindSKSERuntime, Version: "2.2.6", Architecture: ArchitectureX8664, RuntimeChannel: RuntimeAE16, ABIKey: "skse-api-2", Capabilities: []string{"skse.loader", "skse.plugin_api"}, EvidenceWorkProductID: "wp-skse", EvidenceContentSHA256: hashOf("skse")},
		},
		Requirements: []Requirement{
			{ID: "core-runtime", Clauses: []RequirementClause{
				{ID: "game-clause", ProviderKind: KindGameRuntime, Capability: "game.runtime", ExactVersion: "1.6.1170.0", Architecture: ArchitectureX8664, RuntimeChannel: RuntimeAE16},
				{ID: "skse-clause", ProviderKind: KindSKSERuntime, Capability: "skse.plugin_api", MinVersion: "2.2.6", MaxVersion: "2.2.6", Architecture: ArchitectureX8664, RuntimeChannel: RuntimeAE16, ABIKey: "skse-api-2"},
			}},
			{ID: "native-ready", DependsOn: []string{"core-runtime"}, Clauses: []RequirementClause{
				{ID: "address-clause", ProviderKind: KindAddressLibrary, Capability: "address_library.database", ExactVersion: "11.0.0", RuntimeChannel: RuntimeAE16},
			}},
			{ID: "blocked-example", Clauses: []RequirementClause{
				{ID: "missing-clause", ProviderKind: KindTool, Capability: "tool.generator", MinVersion: "3.0.0", Architecture: ArchitectureX8664, RuntimeChannel: RuntimeTooling},
				{ID: "mismatch-clause", ProviderKind: KindSKSERuntime, Capability: "skse.plugin_api", MinVersion: "9.0.0", Architecture: ArchitectureNotApplicable, RuntimeChannel: RuntimeVR, ABIKey: "skse-api-9"},
			}},
		},
	}
	inputRaw, _ := json.Marshal(input)
	out, err := BuildFromRaw(indexRaw, inputRaw)
	if err != nil {
		t.Fatalf("BuildFromRaw: %v", err)
	}
	if out.Counts.SatisfiedRequirements != 2 || out.Counts.BlockedRequirements != 1 || out.CompatibilityAdmissible {
		t.Fatalf("unexpected admission/counts: admissible=%v counts=%+v", out.CompatibilityAdmissible, out.Counts)
	}
	var blocked RequirementResult
	for _, result := range out.Requirements {
		if result.ID == "blocked-example" {
			blocked = result
		}
	}
	got := map[string]bool{}
	for _, blocker := range blocked.Blockers {
		got[blocker.Code] = true
	}
	for _, code := range []string{"missing_capability", "abi_constraint_unsatisfied", "architecture_constraint_unsatisfied", "runtime_channel_constraint_unsatisfied", "version_constraint_unsatisfied"} {
		if !got[code] {
			t.Fatalf("missing blocker code %q in %+v", code, blocked.Blockers)
		}
	}
	if out.Safety.NameRegexCapabilityInferenceAllowed || !out.Safety.ExactABIAttestationRequired || out.Safety.InstallationAuthorized || out.Safety.LoadOrderPlanningAuthorized {
		t.Fatalf("unsafe output: %+v", out.Safety)
	}
	if out.AttestationSHA256 == "" || out.SourceEvent134DocumentSHA256 == "" {
		t.Fatal("missing deterministic identities")
	}
}

func TestDependencyUnsatisfiedPropagates(t *testing.T) {
	indexRaw := fixtureEvent134(t)
	input := InputDocument{SchemaVersion: InputSchemaVersion,
		Observations: []Observation{{ID: "game-observation", Kind: KindGameRuntime, Version: "1.6.1170.0", Architecture: ArchitectureX8664, RuntimeChannel: RuntimeAE16, Capabilities: []string{"game.runtime"}, EvidenceWorkProductID: "wp-game", EvidenceContentSHA256: hashOf("game")}},
		Requirements: []Requirement{
			{ID: "base-requirement", Clauses: []RequirementClause{{ID: "missing-clause", ProviderKind: KindTool, Capability: "tool.missing"}}},
			{ID: "dependent-requirement", DependsOn: []string{"base-requirement"}, Clauses: []RequirementClause{{ID: "game-clause", ProviderKind: KindGameRuntime, Capability: "game.runtime"}}},
		},
	}
	raw, _ := json.Marshal(input)
	out, err := BuildFromRaw(indexRaw, raw)
	if err != nil {
		t.Fatal(err)
	}
	for _, result := range out.Requirements {
		if result.ID == "dependent-requirement" {
			if result.Satisfied || len(result.Blockers) != 1 || result.Blockers[0].Code != "dependency_unsatisfied" {
				t.Fatalf("unexpected dependent result: %+v", result)
			}
			return
		}
	}
	t.Fatal("dependent requirement result missing")
}

func TestRejectsTamperedEvent134AndAmbiguousInput(t *testing.T) {
	indexRaw := fixtureEvent134(t)
	var index Event134IndexDocument
	if err := json.Unmarshal(indexRaw, &index); err != nil {
		t.Fatal(err)
	}
	index.Counts.HotEvidence--
	index.IndexSHA256 = ""
	index.IndexSHA256, _ = canonicalSHA(index)
	tampered, _ := json.Marshal(index)
	input := `{"schema_version":"modops.event135-capability-attestation-input.v1","observations":[],"requirements":[]}`
	if _, err := BuildFromRaw(tampered, []byte(input)); err == nil || !strings.Contains(err.Error(), "aggregate count or byte drift") {
		t.Fatalf("expected Event134 aggregate drift rejection, got %v", err)
	}

	duplicate := `{"schema_version":"modops.event135-capability-attestation-input.v1","schema_version":"modops.event135-capability-attestation-input.v1","observations":[],"requirements":[]}`
	if _, err := BuildFromRaw(indexRaw, []byte(duplicate)); err == nil || !strings.Contains(err.Error(), "duplicate JSON object key") {
		t.Fatalf("expected duplicate-key rejection, got %v", err)
	}
	wrongCase := `{"Schema_Version":"modops.event135-capability-attestation-input.v1","observations":[],"requirements":[]}`
	if _, err := BuildFromRaw(indexRaw, []byte(wrongCase)); err == nil || !strings.Contains(err.Error(), "canonical lowercase snake_case") {
		t.Fatalf("expected canonical-key rejection, got %v", err)
	}
}

func TestRejectsEvidenceDriftCycleNonCanonicalVersionAndMissingABI(t *testing.T) {
	indexRaw := fixtureEvent134(t)
	cases := []InputDocument{
		{SchemaVersion: InputSchemaVersion, Observations: []Observation{{ID: "game-observation", Kind: KindGameRuntime, Version: "1.6.1170.0", Architecture: ArchitectureX8664, RuntimeChannel: RuntimeAE16, Capabilities: []string{"game.runtime"}, EvidenceWorkProductID: "wp-game", EvidenceContentSHA256: hashOf("wrong")}}, Requirements: []Requirement{{ID: "req-one", Clauses: []RequirementClause{{ID: "game-clause", ProviderKind: KindGameRuntime, Capability: "game.runtime"}}}}},
		{SchemaVersion: InputSchemaVersion, Observations: []Observation{{ID: "game-observation", Kind: KindGameRuntime, Version: "01.6.1170.0", Architecture: ArchitectureX8664, RuntimeChannel: RuntimeAE16, Capabilities: []string{"game.runtime"}, EvidenceWorkProductID: "wp-game", EvidenceContentSHA256: hashOf("game")}}, Requirements: []Requirement{{ID: "req-one", Clauses: []RequirementClause{{ID: "game-clause", ProviderKind: KindGameRuntime, Capability: "game.runtime"}}}}},
		{SchemaVersion: InputSchemaVersion, Observations: []Observation{{ID: "game-observation", Kind: KindGameRuntime, Version: "1.6.1170.0", Architecture: ArchitectureX8664, RuntimeChannel: RuntimeAE16, Capabilities: []string{"game.runtime"}, EvidenceWorkProductID: "wp-game", EvidenceContentSHA256: hashOf("game")}}, Requirements: []Requirement{{ID: "req-one", DependsOn: []string{"req-two"}, Clauses: []RequirementClause{{ID: "game-clause", ProviderKind: KindGameRuntime, Capability: "game.runtime"}}}, {ID: "req-two", DependsOn: []string{"req-one"}, Clauses: []RequirementClause{{ID: "game-clause-two", ProviderKind: KindGameRuntime, Capability: "game.runtime"}}}}},
		{SchemaVersion: InputSchemaVersion, Observations: []Observation{{ID: "skse-observation", Kind: KindSKSERuntime, Version: "2.2.6", Architecture: ArchitectureX8664, RuntimeChannel: RuntimeAE16, Capabilities: []string{"skse.plugin_api"}, EvidenceWorkProductID: "wp-skse", EvidenceContentSHA256: hashOf("skse")}}, Requirements: []Requirement{{ID: "req-one", Clauses: []RequirementClause{{ID: "skse-clause", ProviderKind: KindSKSERuntime, Capability: "skse.plugin_api"}}}}},
	}
	for i, input := range cases {
		raw, _ := json.Marshal(input)
		if _, err := BuildFromRaw(indexRaw, raw); err == nil {
			t.Fatalf("case %d unexpectedly passed", i)
		}
	}
}

func fixtureEvent134(t *testing.T) []byte {
	t.Helper()
	workProducts := []Event134WorkProduct{
		{ID: "wp-addresslib", Kind: "validation_receipt", SourceIdentitySHA256: hashOf("source-addresslib"), ContentSHA256: hashOf("addresslib"), SizeBytes: 10, Status: StatusVerifiedPresent, EvidenceRefs: []string{"ev-addresslib"}},
		{ID: "wp-game", Kind: "validation_receipt", SourceIdentitySHA256: hashOf("source-game"), ContentSHA256: hashOf("game"), SizeBytes: 10, Status: StatusVerifiedPresent, EvidenceRefs: []string{"ev-game"}},
		{ID: "wp-skse", Kind: "validation_receipt", SourceIdentitySHA256: hashOf("source-skse"), ContentSHA256: hashOf("skse"), SizeBytes: 10, Status: StatusVerifiedPresent, EvidenceRefs: []string{"ev-skse"}},
	}
	evidence := []Event134EvidenceRecord{
		{ID: "ev-addresslib", SubjectWorkProductID: "wp-addresslib", SubjectContentSHA256: hashOf("addresslib"), Tier: "hot", ContentSHA256: hashOf("evidence-addresslib"), SizeBytes: 5, RetentionClass: "active"},
		{ID: "ev-game", SubjectWorkProductID: "wp-game", SubjectContentSHA256: hashOf("game"), Tier: "hot", ContentSHA256: hashOf("evidence-game"), SizeBytes: 5, RetentionClass: "active"},
		{ID: "ev-skse", SubjectWorkProductID: "wp-skse", SubjectContentSHA256: hashOf("skse"), Tier: "hot", ContentSHA256: hashOf("evidence-skse"), SizeBytes: 5, RetentionClass: "active"},
	}
	hotSHA, err := canonicalSHA(evidence)
	if err != nil {
		t.Fatal(err)
	}
	coldSHA, err := canonicalSHA([]Event134EvidenceRecord{})
	if err != nil {
		t.Fatal(err)
	}
	inputSHA := hashOf("event134-input")
	handoff := struct {
		InputDocumentSHA256        string                `json:"input_document_sha256"`
		WorkProducts               []Event134WorkProduct `json:"work_products"`
		HotEvidenceManifestSHA256  string                `json:"hot_evidence_manifest_sha256"`
		ColdEvidenceManifestSHA256 string                `json:"cold_evidence_manifest_sha256"`
	}{inputSHA, workProducts, hotSHA, coldSHA}
	handoffSHA, err := canonicalSHA(handoff)
	if err != nil {
		t.Fatal(err)
	}
	index := Event134IndexDocument{
		SchemaVersion: Event134IndexSchema, Event: 134, ParentEvent: 133,
		InputDocumentSHA256: inputSHA, WorkProducts: workProducts, Evidence: evidence,
		Counts:                    Event134Counts{WorkProducts: 3, VerifiedPresent: 3, EvidenceRecords: 3, HotEvidence: 3, ReferencedEvidence: 3, WorkProductBytes: 30, EvidenceBytes: 15},
		HotEvidenceManifestSHA256: hotSHA, ColdEvidenceManifestSHA256: coldSHA, HandoffSHA256: handoffSHA,
		Safety: Event134SafetyBoundary{DevelopmentOnly: true, ExactIdentityRequired: true, HotColdEvidenceSeparated: true, ColdEvidenceRestoreVerificationRequired: true, ContentAddressedEvidenceRequired: true, DeterministicHandoff: true},
	}
	sha, err := canonicalSHA(index)
	if err != nil {
		t.Fatal(err)
	}
	index.IndexSHA256 = sha
	raw, err := json.Marshal(index)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func hashOf(value string) string {
	b, _ := canonicalSHA(value)
	return b
}
