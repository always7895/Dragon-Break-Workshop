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

type runtimeEvidencePacketAdmissionContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

func TestRuntimeEvidencePacketAdmissionContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-runtime-evidence-packet-admission-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read runtime evidence packet admission contract: %v", err)
	}
	var contract map[string]json.RawMessage
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode runtime evidence packet admission contract: %v", err)
	}
	expectedTopLevel := []string{
		"bound_files",
		"bounded_evidence_metadata_required",
		"collector_authorization_verified_by_this_subgate",
		"complete_candidate_coverage_required",
		"complete_observation_requirement_coverage_required",
		"deterministic_input_order_independence_required",
		"development_only",
		"event",
		"exact_candidate_identity_and_review_binding_required",
		"exact_handoff_identity_required",
		"exact_packet_to_handoff_binding_required",
		"failed_or_unavailable_observation_preserved_without_qualification",
		"local_runtime_capture_declaration_is_not_verification",
		"parent_event",
		"proposal_only",
		"public_release_boundary",
		"real_runtime_capacity_claimed",
		"real_runtime_qualification_established",
		"required_cli",
		"required_package",
		"required_tests",
		"runtime_evidence_collected_by_this_subgate",
		"safety_boundary",
		"schema_version",
		"strict_raw_json_cli_admission_required",
		"synthetic_fixture_runtime_qualification_allowed",
		"synthetic_fixture_structural_admission_allowed",
		"trusted_complete_fresh_observation_metadata_required",
		"validated_runtime_evidence_handoff_receipt_required",
	}
	actualTopLevel := make([]string, 0, len(contract))
	for key := range contract {
		actualTopLevel = append(actualTopLevel, key)
	}
	sort.Strings(actualTopLevel)
	if !equalRuntimeEvidencePacketAdmissionStrings(actualTopLevel, expectedTopLevel) {
		t.Fatalf("top-level contract key drift:\nactual=%#v\nexpected=%#v", actualTopLevel, expectedTopLevel)
	}

	if runtimePacketContractString(t, contract, "schema_version") != "modops.event142-runtime-evidence-packet-admission-contract.v1" || runtimePacketContractInt(t, contract, "event") != 142 || runtimePacketContractInt(t, contract, "parent_event") != 141 {
		t.Fatalf("unexpected packet admission contract identity")
	}
	for _, key := range []string{
		"development_only",
		"proposal_only",
		"validated_runtime_evidence_handoff_receipt_required",
		"exact_handoff_identity_required",
		"exact_packet_to_handoff_binding_required",
		"exact_candidate_identity_and_review_binding_required",
		"complete_candidate_coverage_required",
		"complete_observation_requirement_coverage_required",
		"bounded_evidence_metadata_required",
		"trusted_complete_fresh_observation_metadata_required",
		"failed_or_unavailable_observation_preserved_without_qualification",
		"synthetic_fixture_structural_admission_allowed",
		"local_runtime_capture_declaration_is_not_verification",
		"strict_raw_json_cli_admission_required",
		"deterministic_input_order_independence_required",
	} {
		if !runtimePacketContractBool(t, contract, key) {
			t.Fatalf("required fail-closed contract flag %q is false", key)
		}
	}
	for _, key := range []string{
		"synthetic_fixture_runtime_qualification_allowed",
		"collector_authorization_verified_by_this_subgate",
		"runtime_evidence_collected_by_this_subgate",
		"real_runtime_qualification_established",
		"real_runtime_capacity_claimed",
	} {
		if runtimePacketContractBool(t, contract, key) {
			t.Fatalf("runtime qualification boundary flag %q is open", key)
		}
	}
	if runtimePacketContractString(t, contract, "required_package") != "./internal/modexpansion" || runtimePacketContractString(t, contract, "required_cli") != "./cmd/modops-event142-runtime-evidence-packet-admission" {
		t.Fatalf("unexpected required package or CLI")
	}

	var publicBoundary map[string]json.RawMessage
	runtimePacketContractDecode(t, contract, "public_release_boundary", &publicBoundary)
	if runtimePacketRawBool(t, publicBoundary, "public_snapshot_authorized") || !runtimePacketRawBool(t, publicBoundary, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || runtimePacketRawString(t, publicBoundary, "required_privacy_check") != "scripts/check_public_privacy.py" || !runtimePacketRawBool(t, publicBoundary, "privacy_or_secret_finding_fails_closed") {
		t.Fatalf("public-release privacy boundary drift")
	}
	var safety map[string]bool
	runtimePacketContractDecode(t, contract, "safety_boundary", &safety)
	for name, value := range safety {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedTests := []string{
		"TestRuntimeEvidencePacketAdmissionAcceptsSyntheticStructureWithoutQualification",
		"TestRuntimeEvidencePacketAdmissionContractBindings",
		"TestRuntimeEvidencePacketAdmissionIsDeterministicAcrossInputOrder",
		"TestRuntimeEvidencePacketAdmissionPreservesFailedObservationWithoutQualification",
		"TestRuntimeEvidencePacketAdmissionRejectsCandidateCoverageDrift",
		"TestRuntimeEvidencePacketAdmissionRejectsHandoffIdentityDrift",
		"TestRuntimeEvidencePacketAdmissionRejectsObservationCoverageDrift",
		"TestRuntimeEvidencePacketAdmissionRejectsPacketBindingDrift",
		"TestRuntimeEvidencePacketAdmissionRejectsStaleObservation",
	}
	var actualTests []string
	runtimePacketContractDecode(t, contract, "required_tests", &actualTests)
	sort.Strings(actualTests)
	if !equalRuntimeEvidencePacketAdmissionStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	expectedFiles := []string{
		"cmd/modops-event142-runtime-evidence-packet-admission/main.go",
		"config/event142-runtime-evidence-handoff-contract.json",
		"config/event142-runtime-evidence-handoff-validation-receipt.json",
		"config/event142-runtime-evidence-packet-admission-policy.json",
		"internal/modexpansion/runtime_evidence_packet.go",
		"internal/modexpansion/runtime_evidence_packet_contract_test.go",
		"internal/modexpansion/runtime_evidence_packet_test.go",
	}
	var boundFiles map[string]runtimeEvidencePacketAdmissionContractFile
	runtimePacketContractDecode(t, contract, "bound_files", &boundFiles)
	actualFiles := make([]string, 0, len(boundFiles))
	for file := range boundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalRuntimeEvidencePacketAdmissionStrings(actualFiles, expectedFiles) {
		t.Fatalf("bound file set drift:\nactual=%#v\nexpected=%#v", actualFiles, expectedFiles)
	}
	for _, file := range expectedFiles {
		if filepath.IsAbs(file) || strings.HasPrefix(filepath.ToSlash(file), "../") {
			t.Fatalf("unsafe contract-bound path %q", file)
		}
		expected := boundFiles[file].GitBlobSHA
		if !validRuntimeEvidencePacketAdmissionGitBlobSHA(expected) {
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

func runtimePacketContractDecode(t *testing.T, contract map[string]json.RawMessage, key string, target any) {
	t.Helper()
	raw, ok := contract[key]
	if !ok {
		t.Fatalf("missing contract key %q", key)
	}
	if err := json.Unmarshal(raw, target); err != nil {
		t.Fatalf("decode contract key %q: %v", key, err)
	}
}

func runtimePacketContractBool(t *testing.T, contract map[string]json.RawMessage, key string) bool {
	t.Helper()
	var value bool
	runtimePacketContractDecode(t, contract, key, &value)
	return value
}

func runtimePacketContractInt(t *testing.T, contract map[string]json.RawMessage, key string) int {
	t.Helper()
	var value int
	runtimePacketContractDecode(t, contract, key, &value)
	return value
}

func runtimePacketContractString(t *testing.T, contract map[string]json.RawMessage, key string) string {
	t.Helper()
	var value string
	runtimePacketContractDecode(t, contract, key, &value)
	return value
}

func runtimePacketRawBool(t *testing.T, values map[string]json.RawMessage, key string) bool {
	t.Helper()
	var value bool
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid boolean field %q", key)
	}
	return value
}

func runtimePacketRawString(t *testing.T, values map[string]json.RawMessage, key string) string {
	t.Helper()
	var value string
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid string field %q", key)
	}
	return value
}

func validRuntimeEvidencePacketAdmissionGitBlobSHA(value string) bool {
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

func equalRuntimeEvidencePacketAdmissionStrings(left, right []string) bool {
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
