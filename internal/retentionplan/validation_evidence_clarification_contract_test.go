package retentionplan

import (
	"crypto/sha1"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

type validationEvidenceClarificationFixture struct {
	SchemaVersion           string `json:"schema_version"`
	Event                   int    `json:"event"`
	ParentEvent             int    `json:"parent_event"`
	Purpose                 string `json:"purpose"`
	DevelopmentOnly         bool   `json:"development_only"`
	PlanningOnly            bool   `json:"planning_only"`
	ProductionScopeIncluded bool   `json:"production_scope_included"`
	ActualLaneSemantics     struct {
		GoVetResult                            string `json:"go_vet_result"`
		WindowsRaceResult                      string `json:"windows_race_result"`
		WindowsRaceTestsExecuted               bool   `json:"windows_race_tests_executed"`
		WindowsRacePassMayBeClaimed            bool   `json:"windows_race_pass_may_be_claimed"`
		ExactHeadGatePassedWithPermittedDefer bool   `json:"exact_head_gate_passed_with_permitted_race_defer"`
	} `json:"actual_lane_semantics"`
	Interpretation struct {
		PriorCombinedGateLabelsAreGateLevelOnly bool `json:"prior_combined_vet_and_windows_race_pass_labels_are_gate_level_only"`
		PriorParityBooleanNotExecutedRacePass    bool `json:"prior_windows_race_parity_boolean_must_not_be_interpreted_as_executed_race_pass"`
		SupersedesRaceInterpretationOnly         bool `json:"this_clarification_supersedes_only_the_race_execution_interpretation"`
		ProductSourceSemanticsChanged            bool `json:"validated_product_source_semantics_changed"`
		DeletionOrRuntimeAuthorityChanged         bool `json:"deletion_or_runtime_authority_changed"`
	} `json:"interpretation"`
	AffectedReceipts []struct {
		Path       string `json:"path"`
		GitBlobSHA string `json:"git_blob_sha"`
	} `json:"affected_receipts"`
	SafetyBoundary map[string]bool `json:"safety_boundary"`
}

type predeleteClarificationContractFixture struct {
	ValidationEvidenceClarificationRequired bool   `json:"validation_evidence_clarification_required"`
	ValidationEvidenceClarificationPath     string `json:"validation_evidence_clarification_path"`
	GoVetEvidenceResult                     string `json:"go_vet_evidence_result"`
	WindowsRaceEvidenceResult               string `json:"windows_race_evidence_result"`
	WindowsRaceTestsExecuted                bool   `json:"windows_race_tests_executed"`
	WindowsRacePassMayBeClaimed             bool   `json:"windows_race_pass_may_be_claimed"`
	BoundFiles                              map[string]struct {
		GitBlobSHA string `json:"git_blob_sha"`
	} `json:"bound_files"`
}

func TestEvent143ValidationEvidenceClarificationFailsClosedOnDeferredWindowsRace(t *testing.T) {
	root := retentionPlanRepositoryRoot(t)
	clarificationPath := filepath.Join(root, "config", "event143-validation-evidence-clarification.json")
	clarificationRaw, err := os.ReadFile(clarificationPath)
	if err != nil {
		t.Fatalf("read clarification: %v", err)
	}
	var clarification validationEvidenceClarificationFixture
	if err := json.Unmarshal(clarificationRaw, &clarification); err != nil {
		t.Fatalf("decode clarification: %v", err)
	}
	if clarification.SchemaVersion != "modops.event143-validation-evidence-clarification.v1" || clarification.Event != 143 || clarification.ParentEvent != 142 || clarification.Purpose != "RACE_EVIDENCE_LANE_CLARIFICATION" {
		t.Fatalf("unexpected clarification identity: %+v", clarification)
	}
	if !clarification.DevelopmentOnly || !clarification.PlanningOnly || clarification.ProductionScopeIncluded {
		t.Fatal("clarification widened development scope")
	}
	lane := clarification.ActualLaneSemantics
	if lane.GoVetResult != "PASS" || lane.WindowsRaceResult != "DEFERRED_NO_GCC" || lane.WindowsRaceTestsExecuted || lane.WindowsRacePassMayBeClaimed || !lane.ExactHeadGatePassedWithPermittedDefer {
		t.Fatalf("unsafe or inaccurate lane semantics: %+v", lane)
	}
	interpretation := clarification.Interpretation
	if !interpretation.PriorCombinedGateLabelsAreGateLevelOnly || !interpretation.PriorParityBooleanNotExecutedRacePass || !interpretation.SupersedesRaceInterpretationOnly || interpretation.ProductSourceSemanticsChanged || interpretation.DeletionOrRuntimeAuthorityChanged {
		t.Fatalf("unexpected clarification interpretation: %+v", interpretation)
	}
	for name, opened := range clarification.SafetyBoundary {
		if opened {
			t.Fatalf("clarification opened safety boundary %q", name)
		}
	}

	wantReceipts := []struct {
		path string
		sha  string
	}{
		{"config/event142-runtime-evidence-development-closure-validation-receipt.json", "c727e9cd514f24f82727ae61d5247fc9f7800361"},
		{"config/event143-evidence-bound-retention-semantic-trust-validation-receipt.json", "85218938bcd4a780a89f0bdcc31b46cbe817ccff"},
		{"config/event143-semantic-authority-registry-validation-receipt.json", "6126153687fb3a486af3e8856b6acafc196f9b6e"},
		{"config/event143-trusted-semantic-admission-validation-receipt.json", "b4a488bb06d83c65fce05e0e6e8c749d2811ef3c"},
	}
	if len(clarification.AffectedReceipts) != len(wantReceipts) {
		t.Fatalf("affected receipt count = %d, want %d", len(clarification.AffectedReceipts), len(wantReceipts))
	}
	for index, want := range wantReceipts {
		got := clarification.AffectedReceipts[index]
		if got.Path != want.path || got.GitBlobSHA != want.sha {
			t.Fatalf("affected receipt[%d] = %+v, want path=%q sha=%q", index, got, want.path, want.sha)
		}
		raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(got.Path)))
		if err != nil {
			t.Fatalf("read affected receipt %q: %v", got.Path, err)
		}
		if actual := gitBlobSHA1(raw); actual != got.GitBlobSHA {
			t.Fatalf("affected receipt %q blob = %s, want %s", got.Path, actual, got.GitBlobSHA)
		}
	}

	contractRaw, err := os.ReadFile(filepath.Join(root, "config", "event143-predelete-revalidation-request-contract.json"))
	if err != nil {
		t.Fatalf("read pre-delete contract: %v", err)
	}
	var contract predeleteClarificationContractFixture
	if err := json.Unmarshal(contractRaw, &contract); err != nil {
		t.Fatalf("decode pre-delete contract: %v", err)
	}
	if !contract.ValidationEvidenceClarificationRequired || contract.ValidationEvidenceClarificationPath != "config/event143-validation-evidence-clarification.json" {
		t.Fatal("pre-delete contract does not require the evidence clarification")
	}
	if contract.GoVetEvidenceResult != "PASS" || contract.WindowsRaceEvidenceResult != "DEFERRED_NO_GCC" || contract.WindowsRaceTestsExecuted || contract.WindowsRacePassMayBeClaimed {
		t.Fatal("pre-delete contract overclaims Windows race evidence")
	}
	clarificationBinding, ok := contract.BoundFiles["config/event143-validation-evidence-clarification.json"]
	if !ok || clarificationBinding.GitBlobSHA != gitBlobSHA1(clarificationRaw) {
		t.Fatal("pre-delete contract does not exact-byte bind the clarification")
	}
	for _, receipt := range wantReceipts {
		binding, ok := contract.BoundFiles[receipt.path]
		if !ok || binding.GitBlobSHA != receipt.sha {
			t.Fatalf("pre-delete contract does not bind affected receipt %q", receipt.path)
		}
	}
}

func retentionPlanRepositoryRoot(t *testing.T) string {
	t.Helper()
	_, filename, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("resolve test source path")
	}
	return filepath.Clean(filepath.Join(filepath.Dir(filename), "..", ".."))
}

func gitBlobSHA1(raw []byte) string {
	h := sha1.New()
	_, _ = fmt.Fprintf(h, "blob %d%c", len(raw), byte(0))
	_, _ = h.Write(raw)
	return hex.EncodeToString(h.Sum(nil))
}
