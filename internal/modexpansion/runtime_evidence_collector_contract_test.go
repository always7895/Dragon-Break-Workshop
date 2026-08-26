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

type runtimeEvidenceCollectorContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

func TestRuntimeEvidenceCollectorContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-runtime-evidence-collector-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read runtime evidence collector contract: %v", err)
	}
	var contract map[string]json.RawMessage
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode runtime evidence collector contract: %v", err)
	}

	expectedTopLevel := []string{
		"bound_files",
		"build_recipe_identity_required",
		"capture_authorized_by_this_subgate",
		"collector_binary_identity_required",
		"collector_execution_authorized_by_this_subgate",
		"collector_source_identity_required",
		"completed_review_required",
		"complete_observation_requirement_coverage_required",
		"deterministic_input_order_independence_required",
		"development_only",
		"event",
		"exact_runtime_evidence_handoff_binding_required",
		"future_local_windows_capture_required",
		"parent_event",
		"proposal_only",
		"public_release_boundary",
		"real_runtime_capacity_claimed",
		"real_runtime_qualification_established",
		"reproducible_build_required",
		"required_cli",
		"required_package",
		"required_tests",
		"review_evidence_identity_required",
		"safety_boundary",
		"schema_version",
		"separate_capture_authorization_required",
		"strict_raw_json_cli_admission_required",
		"validated_runtime_evidence_packet_admission_receipt_required",
	}
	actualTopLevel := make([]string, 0, len(contract))
	for key := range contract {
		actualTopLevel = append(actualTopLevel, key)
	}
	sort.Strings(actualTopLevel)
	if !equalRuntimeEvidenceCollectorContractStrings(actualTopLevel, expectedTopLevel) {
		t.Fatalf("top-level contract key drift:\nactual=%#v\nexpected=%#v", actualTopLevel, expectedTopLevel)
	}

	if runtimeEvidenceCollectorContractString(t, contract, "schema_version") != "modops.event142-runtime-evidence-collector-provenance-contract.v1" || runtimeEvidenceCollectorContractInt(t, contract, "event") != 142 || runtimeEvidenceCollectorContractInt(t, contract, "parent_event") != 141 {
		t.Fatalf("unexpected runtime evidence collector contract identity")
	}
	for _, key := range []string{
		"development_only",
		"proposal_only",
		"validated_runtime_evidence_packet_admission_receipt_required",
		"exact_runtime_evidence_handoff_binding_required",
		"collector_source_identity_required",
		"collector_binary_identity_required",
		"build_recipe_identity_required",
		"review_evidence_identity_required",
		"reproducible_build_required",
		"completed_review_required",
		"complete_observation_requirement_coverage_required",
		"future_local_windows_capture_required",
		"separate_capture_authorization_required",
		"strict_raw_json_cli_admission_required",
		"deterministic_input_order_independence_required",
	} {
		if !runtimeEvidenceCollectorContractBool(t, contract, key) {
			t.Fatalf("required fail-closed contract flag %q is false", key)
		}
	}
	for _, key := range []string{
		"capture_authorized_by_this_subgate",
		"collector_execution_authorized_by_this_subgate",
		"real_runtime_qualification_established",
		"real_runtime_capacity_claimed",
	} {
		if runtimeEvidenceCollectorContractBool(t, contract, key) {
			t.Fatalf("runtime authority flag %q is open", key)
		}
	}
	if runtimeEvidenceCollectorContractString(t, contract, "required_package") != "./internal/modexpansion" || runtimeEvidenceCollectorContractString(t, contract, "required_cli") != "./cmd/modops-event142-runtime-evidence-collector-contract" {
		t.Fatalf("unexpected required package or CLI")
	}

	var publicBoundary map[string]json.RawMessage
	runtimeEvidenceCollectorContractDecode(t, contract, "public_release_boundary", &publicBoundary)
	if runtimeEvidenceCollectorRawBool(t, publicBoundary, "public_snapshot_authorized") || !runtimeEvidenceCollectorRawBool(t, publicBoundary, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || runtimeEvidenceCollectorRawString(t, publicBoundary, "required_privacy_check") != "scripts/check_public_privacy.py" || !runtimeEvidenceCollectorRawBool(t, publicBoundary, "privacy_or_secret_finding_fails_closed") {
		t.Fatalf("public-release privacy boundary drift")
	}
	var safety map[string]bool
	runtimeEvidenceCollectorContractDecode(t, contract, "safety_boundary", &safety)
	for name, value := range safety {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedTests := []string{
		"TestRuntimeEvidenceCollectorContractAcceptsExecutionNeutralProvenance",
		"TestRuntimeEvidenceCollectorContractBindings",
		"TestRuntimeEvidenceCollectorContractIsDeterministicAcrossInputOrder",
		"TestRuntimeEvidenceCollectorContractRejectsCaptureAuthorizationBypass",
		"TestRuntimeEvidenceCollectorContractRejectsHandoffBindingDrift",
		"TestRuntimeEvidenceCollectorContractRejectsObservationCoverageDrift",
		"TestRuntimeEvidenceCollectorContractRejectsUnauthorizedCapabilityRequest",
		"TestRuntimeEvidenceCollectorContractRejectsUnreviewedOrNonreproducibleProvenance",
	}
	var actualTests []string
	runtimeEvidenceCollectorContractDecode(t, contract, "required_tests", &actualTests)
	sort.Strings(actualTests)
	if !equalRuntimeEvidenceCollectorContractStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	expectedFiles := []string{
		"cmd/modops-event142-runtime-evidence-collector-contract/main.go",
		"config/event142-runtime-evidence-collector-contract-policy.json",
		"config/event142-runtime-evidence-handoff-contract.json",
		"config/event142-runtime-evidence-packet-admission-contract.json",
		"config/event142-runtime-evidence-packet-admission-validation-receipt.json",
		"internal/modexpansion/runtime_evidence_collector.go",
		"internal/modexpansion/runtime_evidence_collector_contract_test.go",
		"internal/modexpansion/runtime_evidence_collector_test.go",
	}
	var boundFiles map[string]runtimeEvidenceCollectorContractFile
	runtimeEvidenceCollectorContractDecode(t, contract, "bound_files", &boundFiles)
	actualFiles := make([]string, 0, len(boundFiles))
	for file := range boundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalRuntimeEvidenceCollectorContractStrings(actualFiles, expectedFiles) {
		t.Fatalf("bound file set drift:\nactual=%#v\nexpected=%#v", actualFiles, expectedFiles)
	}
	for _, file := range expectedFiles {
		if filepath.IsAbs(file) || strings.HasPrefix(filepath.ToSlash(file), "../") {
			t.Fatalf("unsafe contract-bound path %q", file)
		}
		expected := boundFiles[file].GitBlobSHA
		if !validRuntimeEvidenceCollectorGitBlobSHA(expected) {
			t.Fatalf("invalid expected Git blob identity for %q", file)
		}
		cmd := exec.Command("git", "hash-object", "--", file)
		cmd.Dir = root
		output, err := cmd.Output()
		if err != nil {
			t.Fatalf("hash contract-bound file %q: %v", file, err)
		}
		if actual := strings.TrimSpace(string(output)); actual != expected {
			t.Fatalf("contract-bound file identity drift for %q", file)
		}
	}
}

func runtimeEvidenceCollectorContractDecode(t *testing.T, contract map[string]json.RawMessage, key string, target any) {
	t.Helper()
	raw, ok := contract[key]
	if !ok {
		t.Fatalf("missing contract key %q", key)
	}
	if err := json.Unmarshal(raw, target); err != nil {
		t.Fatalf("decode contract key %q: %v", key, err)
	}
}

func runtimeEvidenceCollectorContractBool(t *testing.T, contract map[string]json.RawMessage, key string) bool {
	t.Helper()
	var value bool
	runtimeEvidenceCollectorContractDecode(t, contract, key, &value)
	return value
}

func runtimeEvidenceCollectorContractInt(t *testing.T, contract map[string]json.RawMessage, key string) int {
	t.Helper()
	var value int
	runtimeEvidenceCollectorContractDecode(t, contract, key, &value)
	return value
}

func runtimeEvidenceCollectorContractString(t *testing.T, contract map[string]json.RawMessage, key string) string {
	t.Helper()
	var value string
	runtimeEvidenceCollectorContractDecode(t, contract, key, &value)
	return value
}

func runtimeEvidenceCollectorRawBool(t *testing.T, values map[string]json.RawMessage, key string) bool {
	t.Helper()
	var value bool
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid boolean field %q", key)
	}
	return value
}

func runtimeEvidenceCollectorRawString(t *testing.T, values map[string]json.RawMessage, key string) string {
	t.Helper()
	var value string
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid string field %q", key)
	}
	return value
}

func validRuntimeEvidenceCollectorGitBlobSHA(value string) bool {
	if len(value) != 40 {
		return false
	}
	for _, r := range value {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f')) {
			return false
		}
	}
	return true
}

func equalRuntimeEvidenceCollectorContractStrings(left, right []string) bool {
	if len(left) != len(right) {
		return false
	}
	for index := range left {
		if left[index] != right[index] {
			return false
		}
	}
	return true
}
