package modexpansion

import (
	"encoding/hex"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"testing"
)

type hardwarePressureContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type hardwarePressureContract struct {
	SchemaVersion   string                                  `json:"schema_version"`
	Event           int                                     `json:"event"`
	ParentEvent     int                                     `json:"parent_event"`
	DevelopmentOnly bool                                    `json:"development_only"`
	ProposalOnly    bool                                    `json:"proposal_only"`
	RequiredPackage string                                  `json:"required_package"`
	RequiredCLI     string                                  `json:"required_cli"`
	RequiredTests   []string                                `json:"required_tests"`
	SafetyBoundary  map[string]bool                         `json:"safety_boundary"`
	BoundFiles      map[string]hardwarePressureContractFile `json:"bound_files"`
}

func TestHardwarePressureModelContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-hardware-pressure-model-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read hardware-pressure contract: %v", err)
	}
	var contract hardwarePressureContract
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode hardware-pressure contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event142-hardware-pressure-model-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected hardware-pressure contract identity: %#v", contract)
	}
	if !contract.DevelopmentOnly || !contract.ProposalOnly {
		t.Fatalf("hardware-pressure contract opened a production boundary: %#v", contract)
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-pressure-bound-expansion-plan" {
		t.Fatalf("unexpected required package/CLI: %#v", contract)
	}
	for name, value := range contract.SafetyBoundary {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedTests := []string{
		"TestPressureBoundExpansionAcceptsCompleteConservativeEvidence",
		"TestPressureBoundExpansionIsDeterministicAcrossDetailedEvidenceOrder",
		"TestPressureBoundExpansionRejectsCapacityArithmeticOverflow",
		"TestPressureBoundExpansionRejectsDetailedAggregateDrift",
		"TestPressureBoundExpansionRejectsIncompleteDetailedEvidence",
		"TestPressureBoundExpansionRejectsInsufficientHeadroom",
		"TestPressureBoundExpansionRejectsRequestBeyondHardwareEnvelope",
		"TestPressureBoundExpansionRejectsRuntimeQualificationClaim",
		"TestPressureBoundExpansionRejectsStalePressureEvidence",
		"TestPressureBoundExpansionRejectsUnknownResourceComponents",
	}
	actualTests := append([]string(nil), contract.RequiredTests...)
	sort.Strings(actualTests)
	if !equalStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	expectedFiles := []string{
		"cmd/modops-pressure-bound-expansion-plan/main.go",
		"config/event142-hardware-pressure-model-policy.json",
		"internal/modexpansion/pressure.go",
		"internal/modexpansion/pressure_contract_test.go",
		"internal/modexpansion/pressure_test.go",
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

func validGitBlobSHA(value string) bool {
	if len(value) != 40 || value != strings.ToLower(value) {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}
