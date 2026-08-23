package batchinstallplanner

import (
	"encoding/json"
	"strings"
	"testing"
)

const (
	hashA = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	hashB = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
	hashC = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
	hashD = "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"
	hashE = "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
)

func validEvent135(t *testing.T) Event135Document {
	t.Helper()
	_, sourceDocumentSHA, sourceIndexSHA := event134Binding(t)
	doc := Event135Document{
		SchemaVersion:                Event135Schema,
		Event:                        135,
		ParentEvent:                  134,
		SourceEvent134DocumentSHA256: sourceDocumentSHA,
		SourceEvent134IndexSHA256:    sourceIndexSHA,
		InputDocumentSHA256:          hashC,
		Observations: []Event135Observation{{
			ID:                    "runtime-proof",
			Kind:                  "game_runtime",
			Version:               "1.6.1170",
			Architecture:          "x86_64",
			RuntimeChannel:        "ae_1_6",
			Capabilities:          []string{"runtime.core"},
			EvidenceWorkProductID: "runtime-receipt",
			EvidenceContentSHA256: hashD,
		}},
		Requirements: []Event135Requirement{{
			ID:                    "req-core",
			DependsOn:             []string{},
			Satisfied:             true,
			MatchedObservationIDs: []string{"runtime-proof"},
			Blockers:              []Event135Blocker{},
		}},
		Counts: Event135Counts{
			Observations:          1,
			Requirements:          1,
			SatisfiedRequirements: 1,
			BlockedRequirements:   0,
			Blockers:              0,
		},
		CompatibilityAdmissible: true,
		Safety: Event135SafetyBoundary{
			DevelopmentOnly:                        true,
			ExactVersionAttestationRequired:        true,
			ExactABIAttestationRequired:            true,
			ExactEvidenceBindingRequired:           true,
			NameRegexCapabilityInferenceAllowed:    false,
			CompleteBlockerSetRequired:             true,
			DependencyClosureRequired:              true,
			FilesystemReadAuthorized:               false,
			FilesystemWriteAuthorized:              false,
			ProviderCallsAuthorized:                false,
			NetworkCallsAuthorized:                 false,
			InstallationAuthorized:                 false,
			FormalProfileWriteAuthorized:           false,
			MODActivationAuthorized:                false,
			LOOTExecutionAuthorized:                false,
			LoadOrderPlanningAuthorized:            false,
			LoadOrderApplyAuthorized:               false,
			RuntimeSupervisorIntegrationAuthorized: false,
			CloudAutomaticInvocation:               false,
			SourcePromotionToMainAuthorized:        false,
		},
	}
	sha, err := canonicalSHA(doc)
	if err != nil {
		t.Fatal(err)
	}
	doc.AttestationSHA256 = sha
	return doc
}

func gate(required, verified bool, hash string) GateState {
	return GateState{Required: required, Verified: verified, EvidenceSHA256: hash}
}

func baseInput() InputDocument {
	return InputDocument{
		SchemaVersion:       InputSchemaVersion,
		MaxBatchMods:        8,
		MaxReadOnlyParallel: 4,
		Mods: []ModCandidate{
			{
				ID:                             "alpha-mod",
				Tier:                           TierFoundation,
				InstallMode:                    InstallModeStatic,
				SourceIdentitySHA256:           hashA,
				ContentSHA256:                  hashB,
				SizeBytes:                      100,
				Dependencies:                   []string{},
				RequiredCapabilityRequirements: []string{"req-core"},
				LocalizationGate:               gate(false, false, ""),
				RuntimeGate:                    gate(true, true, hashC),
				Placements: []Placement{
					{Target: "meshes/alpha.nif", SourceSHA256: hashA, EffectiveSHA256: hashA, Normalization: NormalizationIdentity},
					{Target: "textures/shared.dds", SourceSHA256: hashB, EffectiveSHA256: hashB, Normalization: NormalizationIdentity},
				},
			},
			{
				ID:                             "beta-mod",
				Tier:                           TierContent,
				InstallMode:                    InstallModeStatic,
				SourceIdentitySHA256:           hashB,
				ContentSHA256:                  hashC,
				SizeBytes:                      200,
				Dependencies:                   []string{"alpha-mod"},
				RequiredCapabilityRequirements: []string{"req-core"},
				LocalizationGate:               gate(false, false, ""),
				RuntimeGate:                    gate(false, false, ""),
				Placements: []Placement{
					{Target: "scripts/conflict.pex", SourceSHA256: hashB, EffectiveSHA256: hashB, Normalization: NormalizationIdentity},
					{Target: "textures/shared.dds", SourceSHA256: hashB, EffectiveSHA256: hashB, Normalization: NormalizationIdentity},
				},
			},
			{
				ID:                             "gamma-mod",
				Tier:                           TierContent,
				InstallMode:                    InstallModeStatic,
				SourceIdentitySHA256:           hashC,
				ContentSHA256:                  hashD,
				SizeBytes:                      300,
				Dependencies:                   []string{"alpha-mod"},
				RequiredCapabilityRequirements: []string{"req-core"},
				LocalizationGate:               gate(true, true, hashD),
				RuntimeGate:                    gate(false, false, ""),
				Placements: []Placement{
					{Target: "scripts/conflict.pex", SourceSHA256: hashC, EffectiveSHA256: hashC, Normalization: NormalizationIdentity},
					{Target: "textures/gamma.dds", SourceSHA256: hashD, EffectiveSHA256: hashE, Normalization: NormalizationOverlayDelta, NormalizationDeltaSHA256: hashA},
				},
			},
		},
		ConflictReviews: []ConflictReview{{
			Target:       "scripts/conflict.pex",
			Complete:     true,
			Decision:     ConflictDecisionSelectWinner,
			WinnerModID:  "gamma-mod",
			ReviewSHA256: hashE,
		}},
	}
}

func marshalDocs(t *testing.T, event135 Event135Document, input InputDocument) ([]byte, []byte) {
	t.Helper()
	eventRaw, err := json.Marshal(event135)
	if err != nil {
		t.Fatal(err)
	}
	inputRaw, err := json.Marshal(input)
	if err != nil {
		t.Fatal(err)
	}
	return eventRaw, inputRaw
}

func TestBuildDeterministicTieredPlan(t *testing.T) {
	eventRaw, inputRaw := marshalDocs(t, validEvent135(t), baseInput())
	out, err := buildFromRawForTest(t, eventRaw, inputRaw)
	if err != nil {
		t.Fatal(err)
	}
	if !out.PlanAdmissible || len(out.BlockedMods) != 0 {
		t.Fatalf("expected admissible plan, got blocked=%v", out.BlockedMods)
	}
	if len(out.Batches) != 2 || out.Batches[0].Tier != TierFoundation || out.Batches[1].Tier != TierContent {
		t.Fatalf("unexpected batches: %+v", out.Batches)
	}
	if len(out.Conflicts) != 2 || out.Counts.IdenticalOverlaps != 1 || out.Counts.ContentConflicts != 1 || out.Counts.ReviewedContentConflicts != 1 {
		t.Fatalf("unexpected conflicts/counts: %+v %+v", out.Conflicts, out.Counts)
	}
	if out.Counts.OverlayDeltaPlacements != 1 || out.Counts.IdentityPlacements != 5 {
		t.Fatalf("normalization counts drift: %+v", out.Counts)
	}
	var beta PlannedMod
	for _, batch := range out.Batches {
		for _, mod := range batch.Mods {
			if mod.ID == "beta-mod" {
				beta = mod
			}
		}
	}
	if strings.Join(beta.SuppressedTargets, ",") != "scripts/conflict.pex,textures/shared.dds" {
		t.Fatalf("unexpected beta suppression: %+v", beta.SuppressedTargets)
	}
	if out.Safety.MutationAuthorized || out.Safety.InstallationAuthorized || out.Safety.LoadOrderPlanningAuthorized || !out.Safety.SingleWriterRequired || !out.Safety.RollbackRequired {
		t.Fatalf("safety boundary drift: %+v", out.Safety)
	}
	if out.PlanSHA256 == "" {
		t.Fatal("missing plan hash")
	}
	out2, err := buildFromRawForTest(t, eventRaw, inputRaw)
	if err != nil {
		t.Fatal(err)
	}
	if out.PlanSHA256 != out2.PlanSHA256 {
		t.Fatal("plan is not deterministic")
	}
}

func TestUnreviewedConflictBlocksMembersAndDependents(t *testing.T) {
	input := baseInput()
	input.ConflictReviews = nil
	input.Mods = append(input.Mods, ModCandidate{
		ID:                             "delta-mod",
		Tier:                           TierPatch,
		InstallMode:                    InstallModeStatic,
		SourceIdentitySHA256:           hashD,
		ContentSHA256:                  hashE,
		SizeBytes:                      50,
		Dependencies:                   []string{"beta-mod"},
		RequiredCapabilityRequirements: []string{"req-core"},
		LocalizationGate:               gate(false, false, ""),
		RuntimeGate:                    gate(false, false, ""),
		Placements:                     []Placement{{Target: "patches/delta.esp", SourceSHA256: hashD, EffectiveSHA256: hashD, Normalization: NormalizationIdentity}},
	})
	eventRaw, inputRaw := marshalDocs(t, validEvent135(t), input)
	out, err := buildFromRawForTest(t, eventRaw, inputRaw)
	if err != nil {
		t.Fatal(err)
	}
	if out.PlanAdmissible {
		t.Fatal("unreviewed content conflict must fail closed")
	}
	blocked := map[string][]string{}
	for _, item := range out.BlockedMods {
		blocked[item.ModID] = item.Codes
	}
	if !contains(blocked["beta-mod"], "conflict_unresolved") || !contains(blocked["gamma-mod"], "conflict_unresolved") || !contains(blocked["delta-mod"], "dependency_blocked") {
		t.Fatalf("unexpected blockers: %+v", blocked)
	}
}

func TestUnsupportedInstallerContractBlocksCandidate(t *testing.T) {
	input := baseInput()
	input.Mods[0].InstallMode = InstallModeFOMOD
	eventRaw, inputRaw := marshalDocs(t, validEvent135(t), input)
	out, err := buildFromRawForTest(t, eventRaw, inputRaw)
	if err != nil {
		t.Fatal(err)
	}
	if out.PlanAdmissible || len(out.BlockedMods) == 0 || !contains(out.BlockedMods[0].Codes, "installer_contract_unavailable") {
		t.Fatalf("unsupported installer did not fail closed: %+v", out.BlockedMods)
	}
}

func TestRejectsReservedWindowsTargetAndExtraReview(t *testing.T) {
	input := baseInput()
	input.Mods[0].Placements[0].Target = "meshes/CON.cache.nif"
	eventRaw, inputRaw := marshalDocs(t, validEvent135(t), input)
	if _, err := buildFromRawForTest(t, eventRaw, inputRaw); err == nil || !strings.Contains(err.Error(), "reserved Windows device") {
		t.Fatalf("expected reserved-device rejection, got %v", err)
	}

	input = baseInput()
	input.ConflictReviews = append(input.ConflictReviews, ConflictReview{Target: "meshes/alpha.nif", Complete: true, Decision: ConflictDecisionBlockTarget, ReviewSHA256: hashA})
	eventRaw, inputRaw = marshalDocs(t, validEvent135(t), input)
	if _, err := buildFromRawForTest(t, eventRaw, inputRaw); err == nil || !strings.Contains(err.Error(), "does not bind a differing-content conflict") {
		t.Fatalf("expected extra-review rejection, got %v", err)
	}
}

func TestRejectsUpstreamSafetyDriftEvenWithRecomputedHash(t *testing.T) {
	doc := validEvent135(t)
	doc.Safety.FilesystemReadAuthorized = true
	doc.AttestationSHA256 = ""
	sha, err := canonicalSHA(doc)
	if err != nil {
		t.Fatal(err)
	}
	doc.AttestationSHA256 = sha
	eventRaw, inputRaw := marshalDocs(t, doc, baseInput())
	if _, err := buildFromRawForTest(t, eventRaw, inputRaw); err == nil || !strings.Contains(err.Error(), "safety boundary") {
		t.Fatalf("expected upstream safety rejection, got %v", err)
	}
}

func TestRejectsTamperedEvent135ObservationAndDependencyClosure(t *testing.T) {
	t.Run("observation semantics", func(t *testing.T) {
		doc := validEvent135(t)
		doc.Observations[0].Kind = "unknown_runtime"
		doc.AttestationSHA256 = ""
		sha, err := canonicalSHA(doc)
		if err != nil {
			t.Fatal(err)
		}
		doc.AttestationSHA256 = sha
		eventRaw, inputRaw := marshalDocs(t, doc, baseInput())
		if _, err := buildFromRawForTest(t, eventRaw, inputRaw); err == nil || !strings.Contains(err.Error(), "unsupported kind") {
			t.Fatalf("expected tampered observation rejection, got %v", err)
		}
	})

	t.Run("dependency blocker coverage", func(t *testing.T) {
		doc := validEvent135(t)
		doc.Requirements = []Event135Requirement{
			{
				ID:                    "req-base",
				DependsOn:             []string{},
				Satisfied:             false,
				MatchedObservationIDs: []string{},
				Blockers: []Event135Blocker{{
					RequirementID: "req-base",
					ClauseID:      "clause-base",
					Code:          "missing_capability",
				}},
			},
			{
				ID:                    "req-core",
				DependsOn:             []string{"req-base"},
				Satisfied:             true,
				MatchedObservationIDs: []string{"runtime-proof"},
				Blockers:              []Event135Blocker{},
			},
		}
		doc.Counts = Event135Counts{Observations: 1, Requirements: 2, SatisfiedRequirements: 1, BlockedRequirements: 1, Blockers: 1}
		doc.CompatibilityAdmissible = false
		doc.AttestationSHA256 = ""
		sha, err := canonicalSHA(doc)
		if err != nil {
			t.Fatal(err)
		}
		doc.AttestationSHA256 = sha
		eventRaw, inputRaw := marshalDocs(t, doc, baseInput())
		if _, err := buildFromRawForTest(t, eventRaw, inputRaw); err == nil || !strings.Contains(err.Error(), "dependency blocker coverage drift") {
			t.Fatalf("expected dependency blocker coverage rejection, got %v", err)
		}
	})
}

func TestRejectsDuplicateJSONKey(t *testing.T) {
	doc := validEvent135(t)
	eventRaw, _ := json.Marshal(doc)
	badInput := []byte(`{"schema_version":"` + InputSchemaVersion + `","max_batch_mods":2,"max_batch_mods":3,"max_read_only_parallel":1,"mods":[],"conflict_reviews":[]}`)
	if _, err := buildFromRawForTest(t, eventRaw, badInput); err == nil || !strings.Contains(err.Error(), "duplicate JSON object key") {
		t.Fatalf("expected duplicate-key rejection, got %v", err)
	}
}

func contains(values []string, target string) bool {
	for _, value := range values {
		if value == target {
			return true
		}
	}
	return false
}
