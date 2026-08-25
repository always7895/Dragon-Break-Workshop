package modexpansion

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"testing"
)

type masterPressureIntegrationContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type masterPressureIntegrationContract struct {
	SchemaVersion                                 string                                           `json:"schema_version"`
	Event                                         int                                              `json:"event"`
	ParentEvent                                   int                                              `json:"parent_event"`
	DevelopmentOnly                               bool                                             `json:"development_only"`
	ProposalOnly                                  bool                                             `json:"proposal_only"`
	ValidatedHardwarePressureSubgateRequired      bool                                             `json:"validated_hardware_pressure_subgate_required"`
	ValidatedCanaryRollbackCleanupSubgateRequired bool                                             `json:"validated_canary_rollback_cleanup_subgate_required"`
	MasterStrictControlDocumentPathRequired       bool                                             `json:"master_strict_control_document_path_required"`
	DetailedResourceEvidenceRequired              bool                                             `json:"detailed_resource_evidence_required"`
	HardwarePressureEvidenceRequired              bool                                             `json:"hardware_pressure_evidence_required"`
	PressureBoundPlanOutputRequired               bool                                             `json:"pressure_bound_plan_output_required"`
	RuntimeQualificationClaimRejected             bool                                             `json:"runtime_qualification_claim_rejected"`
	StrictRawJSONCLIAdmissionRequired             bool                                             `json:"strict_raw_json_cli_admission_required"`
	RequiredPackage                               string                                           `json:"required_package"`
	RequiredCLI                                   string                                           `json:"required_cli"`
	RequiredTests                                 []string                                         `json:"required_tests"`
	SafetyBoundary                                map[string]bool                                  `json:"safety_boundary"`
	BoundFiles                                    map[string]masterPressureIntegrationContractFile `json:"bound_files"`
}

func TestMasterStrictPressureIntegrationContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-master-pressure-integration-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read master pressure integration contract: %v", err)
	}
	var contract masterPressureIntegrationContract
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode master pressure integration contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event142-master-pressure-integration-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected master pressure integration contract identity: %#v", contract)
	}
	if !contract.DevelopmentOnly || !contract.ProposalOnly || !contract.ValidatedHardwarePressureSubgateRequired || !contract.ValidatedCanaryRollbackCleanupSubgateRequired {
		t.Fatalf("validated development prerequisite drift: %#v", contract)
	}
	if !contract.MasterStrictControlDocumentPathRequired || !contract.DetailedResourceEvidenceRequired || !contract.HardwarePressureEvidenceRequired || !contract.PressureBoundPlanOutputRequired {
		t.Fatalf("master pressure requirements are incomplete: %#v", contract)
	}
	if !contract.RuntimeQualificationClaimRejected || !contract.StrictRawJSONCLIAdmissionRequired {
		t.Fatalf("fail-closed master pressure requirements are incomplete: %#v", contract)
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-master-strict-plan" {
		t.Fatalf("unexpected required package/CLI: %#v", contract)
	}
	for name, value := range contract.SafetyBoundary {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedTests := []string{
		"TestMasterStrictExpansionBindsPressureEvidence",
		"TestMasterStrictExpansionRejectsMissingDetailedEvidence",
		"TestMasterStrictExpansionRejectsRuntimeQualificationClaim",
		"TestMasterStrictPressureIntegrationContractBindings",
	}
	actualTests := append([]string(nil), contract.RequiredTests...)
	sort.Strings(actualTests)
	if !equalStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	expectedFiles := []string{
		"cmd/modops-event142-master-strict-plan/main.go",
		"config/event142-canary-rollback-cleanup-validation-receipt.json",
		"config/event142-hardware-pressure-model-contract.json",
		"config/event142-hardware-pressure-model-validation-receipt.json",
		"config/event142-master-pressure-integration-policy.json",
		"internal/modexpansion/master_strict.go",
		"internal/modexpansion/master_strict_contract_test.go",
		"internal/modexpansion/master_strict_test.go",
	}
	actualFiles := make([]string, 0, len(contract.BoundFiles))
	for file := range contract.BoundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalStrings(actualFiles, expectedFiles) {
		t.Fatalf("bound file set drift:\nactual=%#v\nexpected=%#v", actualFiles, expectedFiles)
	}
	for _, file := range expectedFiles {
		if filepath.IsAbs(file) || strings.HasPrefix(filepath.ToSlash(file), "../") {
			t.Fatalf("unsafe contract-bound path %q", file)
		}
		expected := contract.BoundFiles[file].GitBlobSHA
		if !validGitBlobSHA(expected) {
			t.Fatalf("invalid expected Git blob identity for %q", file)
		}
		cmd := exec.Command("git", "hash-object", "--", file)
		cmd.Dir = root
		output, err := cmd.Output()
		if err != nil {
			t.Fatalf("hash contract-bound file %q: %v", file, err)
		}
		actual := strings.TrimSpace(string(output))
		if actual != expected {
			t.Fatalf("contract-bound file identity drift for %q", file)
		}
	}
}
