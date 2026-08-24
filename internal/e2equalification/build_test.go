package e2equalification

import (
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/loadorderplan"
)

func TestRequiredScenariosAreStrictlySortedAndUnique(t *testing.T) {
	if len(RequiredScenarios) == 0 {
		t.Fatal("required scenarios must not be empty")
	}
	for i, req := range RequiredScenarios {
		if req.Code == "" || req.ExpectedOutcome == "" {
			t.Fatalf("invalid required scenario at %d", i)
		}
		if i > 0 && RequiredScenarios[i-1].Code >= req.Code {
			t.Fatalf("required scenarios are not strictly sorted at %q", req.Code)
		}
	}
}

func TestBuildQualificationPassesExactCoverage(t *testing.T) {
	plan := loadorderplan.OutputDocument{LoadOrderPlanSHA256: strings.Repeat("1", 64), InputDocumentSHA256: strings.Repeat("2", 64), LoadOrderPlanAdmissible: false}
	in := validInput()
	out, err := buildQualification(plan, strings.Repeat("3", 64), in, strings.Repeat("4", 64))
	if err != nil {
		t.Fatal(err)
	}
	if !out.DevelopmentQualificationPassed || out.InstallationReady || out.PublicSnapshotReady {
		t.Fatalf("unexpected qualification flags: %+v", out)
	}
	if out.Counts.RequiredScenarios != len(RequiredScenarios) || out.Counts.PassedScenarios != len(RequiredScenarios) {
		t.Fatalf("unexpected counts: %+v", out.Counts)
	}
	if out.UpstreamPlanAdmissible {
		t.Fatal("qualification must not rewrite upstream plan admissibility")
	}
	if !validSHA(out.DevelopmentQualificationSHA256) {
		t.Fatal("qualification hash missing")
	}
}

func TestBuildQualificationRejectsRollbackClaimOnNonRollbackScenario(t *testing.T) {
	in := validInput()
	for i := range in.ScenarioResults {
		if in.ScenarioResults[i].Scenario == "deterministic_replay" {
			in.ScenarioResults[i].RollbackVerified = true
			in.ScenarioResults[i].StateEquivalentAfter = true
		}
	}
	_, err := buildQualification(loadorderplan.OutputDocument{}, strings.Repeat("3", 64), in, strings.Repeat("4", 64))
	if err == nil || !strings.Contains(err.Error(), "must not claim rollback evidence") {
		t.Fatalf("expected rollback-claim rejection, got %v", err)
	}
}

func TestBuildQualificationRejectsIncompleteCoverage(t *testing.T) {
	in := validInput()
	in.ScenarioResults = in.ScenarioResults[:len(in.ScenarioResults)-1]
	_, err := buildQualification(loadorderplan.OutputDocument{}, strings.Repeat("3", 64), in, strings.Repeat("4", 64))
	if err == nil || !strings.Contains(err.Error(), "coverage is incomplete") {
		t.Fatalf("expected coverage rejection, got %v", err)
	}
}

func TestBuildQualificationRejectsPublicSnapshotOrFindings(t *testing.T) {
	cases := []func(*InputDocument){
		func(in *InputDocument) { in.PrivacyGate.PublicSnapshotCreated = true },
		func(in *InputDocument) { in.PrivacyGate.PrivacyFindings = 1 },
		func(in *InputDocument) { in.PrivacyGate.SecretFindings = 1 },
		func(in *InputDocument) { in.PrivacyGate.CleanExportRequiredBeforePublicSnapshot = false },
		func(in *InputDocument) { in.PrivacyGate.CheckPublicPrivacyRequiredBeforePublicSnapshot = false },
	}
	for _, mutate := range cases {
		in := validInput()
		mutate(&in)
		if _, err := buildQualification(loadorderplan.OutputDocument{}, strings.Repeat("3", 64), in, strings.Repeat("4", 64)); err == nil {
			t.Fatal("expected privacy gate rejection")
		}
	}
}

func TestStrictJSONRejectsUnknownDuplicateAndNoncanonicalKeys(t *testing.T) {
	valid, err := json.Marshal(validInput())
	if err != nil {
		t.Fatal(err)
	}
	if _, err := decodeStrict[InputDocument](valid, "input"); err != nil {
		t.Fatalf("valid input rejected: %v", err)
	}
	unknown := []byte(`{"schema_version":"modops.event140-end-to-end-development-qualification-input.v1","scenario_results":[],"privacy_gate":{"clean_export_required_before_public_snapshot":true,"check_public_privacy_required_before_public_snapshot":true,"public_snapshot_created":false,"privacy_findings":0,"secret_findings":0,"evidence_sha256":"` + strings.Repeat("a", 64) + `"},"extra":1}`)
	unknown = []byte(strings.ReplaceAll(string(unknown), `\"`, `"`))
	if _, err := decodeStrict[InputDocument](unknown, "input"); err == nil || !strings.Contains(err.Error(), "unknown field") {
		t.Fatalf("expected unknown-field rejection, got %v", err)
	}
	duplicate := []byte(`{"schema_version":"x","schema_version":"y","scenario_results":[],"privacy_gate":{}}`)
	duplicate = []byte(strings.ReplaceAll(string(duplicate), `\"`, `"`))
	if _, err := decodeStrict[InputDocument](duplicate, "input"); err == nil || !strings.Contains(err.Error(), "duplicate JSON object key") {
		t.Fatalf("expected duplicate-key rejection, got %v", err)
	}
	noncanonical := []byte(`{"SchemaVersion":"x","scenario_results":[],"privacy_gate":{}}`)
	noncanonical = []byte(strings.ReplaceAll(string(noncanonical), `\"`, `"`))
	if _, err := decodeStrict[InputDocument](noncanonical, "input"); err == nil || !strings.Contains(err.Error(), "canonical lowercase snake_case") {
		t.Fatalf("expected noncanonical-key rejection, got %v", err)
	}
}

func TestEvent139SafetyRejectsProductionBoundaryDrift(t *testing.T) {
	s := loadorderplan.SafetyBoundary{
		DevelopmentOnly:                       true,
		PlanningOnly:                          true,
		ExactEvent138RebuildRequired:          true,
		ExactPluginReviewCoverageRequired:     true,
		DeterministicTopologicalOrderRequired: true,
		CompletePatchRequirementSetRequired:   true,
		LoadOrderPlanningAuthorized:           true,
	}
	if err := validateEvent139Safety(s); err != nil {
		t.Fatalf("valid safety rejected: %v", err)
	}
	s.LoadOrderApplyAuthorized = true
	if err := validateEvent139Safety(s); err == nil {
		t.Fatal("load-order apply drift accepted")
	}
}

func validInput() InputDocument {
	results := make([]ScenarioResult, 0, len(RequiredScenarios))
	for i, req := range RequiredScenarios {
		rollback := req.RequiresRollback
		results = append(results, ScenarioResult{
			Scenario:             req.Code,
			InputStateSHA256:     strings.Repeat(string(rune('a'+i%6)), 64),
			EvidenceSHA256:       strings.Repeat(string(rune('1'+i%6)), 64),
			ExpectedOutcome:      req.ExpectedOutcome,
			ObservedOutcome:      req.ExpectedOutcome,
			Completed:            true,
			NoProductionWrite:    true,
			RollbackVerified:     rollback,
			StateEquivalentAfter: rollback,
		})
	}
	return InputDocument{
		SchemaVersion:   InputSchemaVersion,
		ScenarioResults: results,
		PrivacyGate: PrivacyGate{
			CleanExportRequiredBeforePublicSnapshot:        true,
			CheckPublicPrivacyRequiredBeforePublicSnapshot: true,
			PublicSnapshotCreated:                          false,
			PrivacyFindings:                                0,
			SecretFindings:                                 0,
			EvidenceSHA256:                                 strings.Repeat("f", 64),
		},
	}
}
