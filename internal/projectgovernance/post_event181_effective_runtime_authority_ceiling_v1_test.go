package projectgovernance

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/effectiveauthority"
)

const (
	eraContract    = "config/post-event181-effective-runtime-authority-ceiling-v1-contract.json"
	eraRegistry    = "config/project-event-registry.json"
	eraAttestation = "config/post-event181-continuing-runtime-authority-admission-v1-attestation.json"
	eraWorkflow    = ".github/workflows/pr-post-event181-effective-runtime-authority-ceiling-v1-self-hosted-validation.yml"
	eraPredReceipt = "config/post-event181-phase-f-real-runtime-qualification-v1-validation-receipt.json"
	eraPredHead    = "b124907c5fcffda4bf19fabfce8d99719983b28f"
)

var eraContractKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_path active_policy_path historical_capability_attestation_path authority_rule historical_capability_is_not_current_authority active_policy_is_current_authority_ceiling missing_or_invalid_active_policy_fails_closed unknown_action_fails_closed duplicate_key_rejection_required strict_unknown_field_rejection_required missing_field_rejection_required development_repository_actions_are_outside_runtime_boundary implementation_paths current_effective_safety_boundary event182_authorized runtime_execution_authorized mod_activation_authorized loot_load_order_apply_authorized production_merge_authorized public_release_authorized source_promotion_authorized receipt_only_child_required receipt_head_revalidation_required validation_requirements public_release_boundary")

func TestPostEvent181EffectiveRuntimeAuthorityCeilingV1(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)

	contractBytes := eraRead(t, root, eraContract)
	contract, err := strictRepairObject(contractBytes, eraContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-effective-runtime-authority-ceiling-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_EFFECTIVE_RUNTIME_AUTHORITY_CEILING_V1" ||
		strictRepairString(contract, "status") != "LOCAL_CANDIDATE_REQUIRED_JOBS_PENDING" ||
		!strictRepairBool(contract, "development_only") || strictRepairBool(contract, "consumes_event_identity") {
		t.Fatal("effective authority ceiling contract identity drifted")
	}
	if strictRepairString(contract, "predecessor_receipt_head") != eraPredHead || strictRepairString(contract, "predecessor_receipt_path") != eraPredReceipt ||
		strictRepairString(contract, "active_policy_path") != eraRegistry || strictRepairString(contract, "historical_capability_attestation_path") != eraAttestation ||
		strictRepairString(contract, "authority_rule") != "EFFECTIVE_RUNTIME_AUTHORITY_EQUALS_HISTORICAL_CAPABILITY_INTERSECT_ACTIVE_POLICY_CEILING" {
		t.Fatal("effective authority ceiling binding drifted")
	}
	for _, key := range []string{
		"historical_capability_is_not_current_authority", "active_policy_is_current_authority_ceiling",
		"missing_or_invalid_active_policy_fails_closed", "unknown_action_fails_closed", "duplicate_key_rejection_required",
		"strict_unknown_field_rejection_required", "missing_field_rejection_required", "development_repository_actions_are_outside_runtime_boundary",
		"receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("effective authority ceiling control disabled: %s", key)
		}
	}
	for _, key := range []string{"event182_authorized", "runtime_execution_authorized", "mod_activation_authorized", "loot_load_order_apply_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(contract, key) {
			t.Fatalf("contract widened current authority: %s", key)
		}
	}

	var attestation struct {
		SafetyBoundary json.RawMessage `json:"safety_boundary"`
	}
	if err := json.Unmarshal(eraRead(t, root, eraAttestation), &attestation); err != nil {
		t.Fatal(err)
	}
	capability, err := effectiveauthority.DecodeStrict(attestation.SafetyBoundary)
	if err != nil {
		t.Fatalf("historical capability boundary is not strict: %v", err)
	}
	if !capability.ModActivationAuthorized || !capability.LootOrLoadOrderApplyAuthorized || !capability.Event182Authorized || !capability.RuntimeOperationalExecutionAuthorized {
		t.Fatal("historical capability evidence no longer exercises the authority-ceiling intersection")
	}

	var registry struct {
		SafetyBoundary json.RawMessage `json:"safety_boundary"`
		Event182       struct {
			Allocated        bool `json:"allocated"`
			Authorized       bool `json:"authorized"`
			Executed         bool `json:"executed"`
			ImpliedNextEvent bool `json:"implied_next_event"`
		} `json:"event182"`
	}
	if err := json.Unmarshal(eraRead(t, root, eraRegistry), &registry); err != nil {
		t.Fatal(err)
	}
	policy, err := effectiveauthority.DecodeStrict(registry.SafetyBoundary)
	if err != nil {
		t.Fatalf("active policy boundary is not strict: %v", err)
	}
	if !effectiveauthority.AllFalse(policy) {
		t.Fatal("current active policy ceiling must remain all false")
	}
	if registry.Event182.Allocated || registry.Event182.Authorized || registry.Event182.Executed || registry.Event182.ImpliedNextEvent {
		t.Fatal("Event182 must remain unallocated and unauthorized")
	}

	effective := effectiveauthority.Resolve(capability, policy)
	if !effectiveauthority.AllFalse(effective) {
		t.Fatal("historical capability escaped the current all-false active policy ceiling")
	}

	var contractRaw struct {
		CurrentEffectiveSafetyBoundary json.RawMessage `json:"current_effective_safety_boundary"`
	}
	if err := json.Unmarshal(contractBytes, &contractRaw); err != nil {
		t.Fatal(err)
	}
	contractBoundary, err := effectiveauthority.DecodeStrict(contractRaw.CurrentEffectiveSafetyBoundary)
	if err != nil || !effectiveauthority.AllFalse(contractBoundary) {
		t.Fatalf("contract effective boundary is not exact all-false: %v", err)
	}

	for _, path := range []string{"AGENTS.md", ".codex/AGENTS.md", "docs/PROJECT_GOVERNANCE.md"} {
		text := string(eraRead(t, root, path))
		for _, marker := range []string{
			"Effective Runtime Authority = Historical Capability ∩ Active Policy Ceiling",
			"config/project-event-registry.json",
			"Historical capability evidence is not current executable authority.",
			"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE",
		} {
			if !strings.Contains(text, marker) {
				t.Fatalf("%s missing controlling authority marker %q", path, marker)
			}
		}
	}

	workflow := string(eraRead(t, root, eraWorkflow))
	if strings.Contains(workflow, "EVENT182_AUTHORIZED=true") || !strings.Contains(workflow, "EVENT182_AUTHORIZED=false") {
		t.Fatal("validation workflow misstates current Event182 authority")
	}
	if !strings.Contains(workflow, "go test -race -count=1 ./...") {
		t.Fatal("validation workflow lost pinned Windows race lane")
	}
}

func eraRead(t *testing.T, root, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return data
}
