package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
)

func TestEvent170RuntimeOperationalExecutionPolicyChangeReviewContract(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	for _, item := range []struct {
		path   string
		fields []string
		schema string
	}{
		{"config/event170-runtime-operational-execution-policy-change-review-contract.json", event170V3ContractFields, "modops.event170-runtime-operational-execution-policy-change-review-contract.v4"},
		{"config/event170-runtime-operational-execution-policy-change-review-policy.json", event170V3PolicyFields, "modops.event170-runtime-operational-execution-policy-change-review-policy.v4"},
		{"validation/checkpoints/event170-runtime-operational-execution-policy-change-review-v1.json", event170V3CheckpointFields, "modops.event170-runtime-operational-execution-policy-change-review-checkpoint.v4"},
	} {
		raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(item.path)))
		if err != nil {
			t.Fatal(err)
		}
		if err := preflightEvent169ReceiptJSON(raw); err != nil {
			t.Fatalf("%s duplicate/trailing JSON: %v", item.path, err)
		}
		var object map[string]json.RawMessage
		if err := json.Unmarshal(raw, &object); err != nil || !exactJSONKeys(object, item.fields) {
			t.Fatalf("%s is not an exact schema", item.path)
		}
		if !event170V3OrderedTopLevelKeys(raw, item.fields) {
			t.Fatalf("%s key order drifted", item.path)
		}
		if string(object["schema_version"]) != strconv.Quote(item.schema) || string(object["event"]) != "170" || string(object["parent_event"]) != "169" || string(object["production_scope_included"]) != "false" {
			t.Fatalf("%s identity or safety drifted", item.path)
		}
	}
	raw, err := os.ReadFile(filepath.Join(root, "config", "event170-runtime-operational-execution-policy-change-review-contract.json"))
	if err != nil {
		t.Fatal(err)
	}
	var contract struct {
		Schema           string            `json:"schema_version"`
		Bindings         map[string]string `json:"immutable_bindings"`
		Hardening        map[string]string `json:"hardening_bindings"`
		Routing          map[string]string `json:"review_routing_bindings"`
		Event169Topology map[string]string `json:"event169_topology_bindings"`
		Bound            map[string]struct {
			SHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		Safety map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatal(err)
	}
	if contract.Schema != "modops.event170-runtime-operational-execution-policy-change-review-contract.v4" {
		t.Fatal("Event170 contract schema drifted")
	}
	expectedBindings := map[string]string{
		"allocation_q": "121ed551587a553db0589a78e2afb5694687af23", "allocation_q_tree": "bd0428bcb6afb5db98b2df95a47c27122beecf46", "allocation_receipt_blob": "f2fa83b7d893327188be695bcf500110f3980903", "allocation_route": "9c1bfff6ed14124a98d0724d42705b1a29c503be", "allocation_route_tree": "c7c82d6e1027426cea678e045cec3b4045a5908c", "allocation_historical_workflow_tree": "60862c95cad63bdb240eac0af84c55933c529fd8", "allocation_contract_blob": "915d6fac6d26918a8bdff1aaf02b4fab64cf283f", "allocation_workflow_blob": "2e8ace228478bbb5c5bff2ea21685db5a358f015", "registry_blob": "1831aba14aa388e75a270c09069d25f297f9f47b", "governance_document_blob": "869e3091c4408a0187c97897443577e0de1a21b9", "event169_final": "03a8e320dd0030dc713ca25e72d44d87b1b06fe3", "event169_final_tree": "720d0a9a114c537e90414ee76f4cad24b58f285b", "event169_request_receipt_blob": "9f30beb9a25d4425b17aec01657e8fc2a19b8913", "event169_request_contract_blob": "bfd5bcaeeb4e73016d278ae5eab3714815c0b8e8", "event169_request_source_blob": "c668901b51f141a46c37d087fc876f1691f561a5", "event169_request_test_blob": "f4a811062ff82364c1ed54f1a129e15140ffa818", "event169_allocation_commit": "0cc59dc872e74bb7b87042be7e092019987a79a5", "event169_allocation_tree": "c251087afc9ced2922b9581e3a8b2dffb0c52445", "event169_allocation_receipt_blob": "35c04701a751bd05b895dbc4c3391da29d351b8b", "event169_hardening_commit": "766dee7016902986bbf5e048e5e8f6edc2e932b0", "event169_hardening_tree": "0e0813c3ea17c6f231ddce91a94be12bb783bab3", "event169_hardening_receipt_blob": "5e0150e787105d2c95786f69aeb588a46a8c8d60", "event169_request_implementation_run": "33161648719", "event169_request_implementation_exact_job": "98817285724", "event169_request_implementation_repro_job": "98817658280", "event169_request_implementation_codeql_job": "98817658165", "event169_request_receipt_head_run": "33162473631", "event169_request_receipt_head_exact_job": "98819976900", "event169_request_receipt_head_repro_job": "98820967826", "event169_request_receipt_head_codeql_job": "98820967830", "event169_allocation_implementation_run": "33150475397", "event169_allocation_implementation_exact_job": "98781035925", "event169_allocation_implementation_repro_job": "98781645501", "event169_allocation_implementation_codeql_job": "98781645532", "event169_allocation_receipt_head_run": "33151329950", "event169_allocation_receipt_head_exact_job": "98783761731", "event169_allocation_receipt_head_repro_job": "98784060018", "event169_allocation_receipt_head_codeql_job": "98784060060", "event169_hardening_implementation_run": "33154889354", "event169_hardening_implementation_exact_job": "98795200433", "event169_hardening_implementation_repro_job": "98795492352", "event169_hardening_implementation_codeql_job": "98795492373", "event169_hardening_receipt_head_run": "33155532840", "event169_hardening_receipt_head_exact_job": "98797283052", "event169_hardening_receipt_head_repro_job": "98797578133", "event169_hardening_receipt_head_codeql_job": "98797578182", "allocation_implementation_run": "33172848637", "allocation_implementation_exact_job": "98853998970", "allocation_implementation_repro_job": "98854326942", "allocation_implementation_codeql_job": "98854326972", "allocation_receipt_head_run": "33173398342", "allocation_receipt_head_exact_job": "98855823342", "allocation_receipt_head_repro_job": "98856154789", "allocation_receipt_head_codeql_job": "98856154580",
	}
	for key, want := range expectedBindings {
		if contract.Bindings[key] != want {
			t.Fatalf("immutable binding %s drifted", key)
		}
	}
	if len(contract.Bindings) != len(expectedBindings) {
		t.Fatal("Event169 immutable bindings drifted")
	}
	if contract.Hardening["c_commit"] != "2cfa4f4abb9ff5b9c36c719989a314eeccfc3db7" || contract.Hardening["c_tree"] != "3c404df9a063ca248caf1bd22ba3e9db7fe8a343" || contract.Hardening["c_parent"] != "ce77580b73dfd9dcce264bb6a1a319cbc1acbda0" || contract.Hardening["implementation_commit"] != "ce77580b73dfd9dcce264bb6a1a319cbc1acbda0" || contract.Hardening["implementation_tree"] != "81fdeb8537e4ca761e89cab930f21fda716c4e01" || contract.Hardening["routing_commit"] != "2a5c244e00c65e6edac1b2841c7428fea9afc7e8" || contract.Hardening["receipt_blob"] != "c4dd2dd91004ef7d6f492c687c97cc345be6d463" || contract.Hardening["workflow_tree"] != "0aa62ce1fa830056acee8d3a71ad6a18c75b2fc2" || contract.Hardening["workflow_blob"] != "3513a91f4e74544419e298aa23d1666755a52e63" {
		t.Fatal("C hardening evidence drifted")
	}
	if !exactEvent170V3MapKeys(contract.Hardening, event170V3HardeningFields) || !exactEvent170V3MapKeys(contract.Bound, event170V3ContractBoundPaths) || !exactEvent170V3MapKeys(contract.Safety, event170V3SafetyFields) {
		t.Fatal("contract nested key set drifted")
	}
	if !exactEvent170V3MapKeys(contract.Routing, event170V3RoutingFields) || contract.Routing["commit"] != "4d2ff8bf3cde59efc11e769a8e75be60130cc874" || contract.Routing["tree"] != "ea086e6c3ef7d17b168b75a37cc48f1cc3814e11" || contract.Routing["parent"] != "2cfa4f4abb9ff5b9c36c719989a314eeccfc3db7" || contract.Routing["workflow_blob"] != "43506615d4d91de15a43cbcfa1f259576428f408" || contract.Routing["workflow_tree"] != "33e9a556742060e3705ece37d80e822dc3b58f22" || contract.Routing["workflow_count"] != "30" {
		t.Fatal("R3 routing binding drifted")
	}
	if !exactStringMap(contract.Event169Topology, event170V3Event169Topology) {
		t.Fatal("Event169 topology evidence drifted")
	}
	if !event170V3OrderedObjectKeys(raw, "review_routing_bindings", event170V3RoutingFields) || !event170V3OrderedObjectKeys(raw, "event169_topology_bindings", event170V3Event169TopologyFields) {
		t.Fatal("contract nested evidence order drifted")
	}
	if !event170V3OrderedObjectKeys(raw, "immutable_bindings", event170V3ImmutableBindingFields) || !event170V3OrderedObjectKeys(raw, "hardening_bindings", event170V3HardeningFields) || !event170V3OrderedObjectKeys(raw, "bound_files", event170V3ContractBoundPaths) || !event170V3OrderedObjectKeys(raw, "safety_boundary", event170V3SafetyFields) || !event170V3BoundValueOrderFor(raw, event170V3ContractBoundPaths) {
		t.Fatal("contract fixed nested order drifted")
	}
	assertEvent170V3TopologyObjects(t, root)
	if len(contract.Bound) != 7 {
		t.Fatal("bound file set drifted")
	}
	for path, binding := range contract.Bound {
		out, err := exec.Command("git", "-C", root, "rev-parse", "0a472b1aab913f80b619efbdb628c0fe9ddb07c6:"+filepath.ToSlash(path)).CombinedOutput()
		if err != nil || strings.TrimSpace(string(out)) != binding.SHA {
			t.Fatalf("bound file %s drifted", path)
		}
	}
	for name, open := range contract.Safety {
		if open {
			t.Fatalf("opened safety boundary %s", name)
		}
	}
}

var event170V3ContractFields = []string{"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included", "exact_event169_request_canonical_bytes_required", "recursive_duplicate_key_rejection_required", "strict_unknown_field_rejection_required", "review_must_remain_inside_admitted_event169_request_window", "independent_runtime_execution_policy_decision_still_required", "fresh_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_still_required", "separate_runtime_operational_execution_gate_required", "policy_change_granted_by_review", "runtime_operational_execution_authorized_by_gate", "runtime_operational_execution_performed_by_gate", "operational_capacity_consumption_authorized_by_gate", "capacity_usable_for_installation", "filesystem_mutation_authorized_by_gate", "deletion_authorized_by_gate", "validation_receipt_path", "non_self_validating_receipt_required", "receipt_containing_head_requires_independent_revalidation", "immutable_bindings", "hardening_bindings", "review_routing_bindings", "event169_topology_bindings", "bound_files", "safety_boundary"}
var event170V3PolicyFields = []string{"schema_version", "event", "parent_event", "scope", "standing_event90_development_only_policy_applied", "review_outcome", "exact_event169_request_binding_required", "review_must_remain_inside_event169_request_window", "upstream_authorization_freshness_may_be_extended", "independent_runtime_execution_policy_decision_still_required", "fresh_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_still_required", "separate_runtime_operational_execution_gate_required", "policy_change_granted_by_this_review", "runtime_operational_execution_authorized_by_this_gate", "runtime_operational_execution_performed_by_this_gate", "operational_capacity_consumption_authorized_by_this_gate", "capacity_usable_for_installation", "runtime_capacity_claim_authorized", "production_capacity_authorized", "installation_authorized", "runtime_action_authorized", "filesystem_observation_authorized", "filesystem_mutation_authorized", "deletion_authorized", "production_scope_included", "cloud_automatic_invocation", "public_snapshot_authorized"}
var event170V3CheckpointFields = []string{"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included", "review_outcome", "exact_event169_request_binding_required", "review_must_remain_inside_event169_request_window", "policy_change_granted", "runtime_operational_execution_authorized", "runtime_operational_execution_performed", "operational_capacity_consumed", "capacity_usable_for_installation", "runtime_capacity_claim_authorized", "production_capacity_authorized", "fresh_runtime_use_authorization_still_required", "independent_runtime_execution_policy_decision_still_required", "independent_runtime_use_authorization_review_still_required", "separate_runtime_operational_execution_gate_required", "filesystem_observation_authorized", "filesystem_mutation_authorized", "installation_authorized", "mod_activation_authorized", "automatic_mod_deletion_authorized", "loot_or_load_order_apply_authorized", "formal_profile_write_authorized", "cloud_automatic_invocation_authorized", "public_snapshot_authorized"}
var event170V3HardeningFields = []string{"c_commit", "c_tree", "c_parent", "implementation_commit", "implementation_tree", "receipt_blob", "workflow_tree", "workflow_blob", "routing_commit", "routing_tree", "implementation_test_blob", "implementation_run", "implementation_exact_job", "implementation_repro_job", "implementation_codeql_job", "implementation_pull_request", "receipt_head_run", "receipt_head_exact_job", "receipt_head_repro_job", "receipt_head_codeql_job"}
var event170V3ContractBoundPaths = []string{".github/workflows/pr-event170-runtime-operational-execution-policy-change-review-v6-self-hosted-validation.yml", "config/event170-runtime-operational-execution-policy-change-review-policy.json", "internal/retentionplan/runtime_operational_execution_policy_change_review.go", "internal/retentionplan/runtime_operational_execution_policy_change_review_test.go", "internal/retentionplan/runtime_operational_execution_policy_change_review_contract_test.go", "internal/retentionplan/runtime_operational_execution_policy_change_review_receipt_test.go", "validation/checkpoints/event170-runtime-operational-execution-policy-change-review-v1.json"}
var event170V3RoutingFields = []string{"commit", "tree", "parent", "workflow_blob", "workflow_tree", "workflow_count"}
var event170V3ImmutableBindingFields = []string{"allocation_q", "allocation_q_tree", "allocation_receipt_blob", "allocation_route", "allocation_route_tree", "allocation_historical_workflow_tree", "allocation_contract_blob", "allocation_workflow_blob", "registry_blob", "governance_document_blob", "event169_final", "event169_final_tree", "event169_request_receipt_blob", "event169_request_contract_blob", "event169_request_source_blob", "event169_request_test_blob", "event169_allocation_commit", "event169_allocation_tree", "event169_allocation_receipt_blob", "event169_hardening_commit", "event169_hardening_tree", "event169_hardening_receipt_blob", "event169_request_implementation_run", "event169_request_implementation_exact_job", "event169_request_implementation_repro_job", "event169_request_implementation_codeql_job", "event169_request_receipt_head_run", "event169_request_receipt_head_exact_job", "event169_request_receipt_head_repro_job", "event169_request_receipt_head_codeql_job", "event169_allocation_implementation_run", "event169_allocation_implementation_exact_job", "event169_allocation_implementation_repro_job", "event169_allocation_implementation_codeql_job", "event169_allocation_receipt_head_run", "event169_allocation_receipt_head_exact_job", "event169_allocation_receipt_head_repro_job", "event169_allocation_receipt_head_codeql_job", "event169_hardening_implementation_run", "event169_hardening_implementation_exact_job", "event169_hardening_implementation_repro_job", "event169_hardening_implementation_codeql_job", "event169_hardening_receipt_head_run", "event169_hardening_receipt_head_exact_job", "event169_hardening_receipt_head_repro_job", "event169_hardening_receipt_head_codeql_job", "allocation_implementation_run", "allocation_implementation_exact_job", "allocation_implementation_repro_job", "allocation_implementation_codeql_job", "allocation_receipt_head_run", "allocation_receipt_head_exact_job", "allocation_receipt_head_repro_job", "allocation_receipt_head_codeql_job"}
var event170V3Event169TopologyFields = []string{"request_route", "request_route_tree", "request_route_parent", "request_workflow_tree", "request_workflow_blob", "request_workflow_count", "request_implementation", "request_implementation_tree", "request_implementation_parent", "request_receipt", "request_receipt_parent", "allocation_route", "allocation_route_tree", "allocation_route_parent", "allocation_workflow_tree", "allocation_workflow_blob", "allocation_workflow_count", "allocation_implementation", "allocation_implementation_tree", "allocation_implementation_parent", "allocation_receipt", "allocation_receipt_parent", "hardening_route", "hardening_route_tree", "hardening_route_parent", "hardening_workflow_tree", "hardening_workflow_blob", "hardening_workflow_count", "hardening_implementation", "hardening_implementation_tree", "hardening_implementation_parent", "hardening_receipt", "hardening_receipt_parent"}
var event170V3Event169Topology = map[string]string{"request_route": "556a157c43d7950f5749beb93b701cbe98ed59e3", "request_route_tree": "5a7140f0a685128c71cc557c34b84c49235857a6", "request_route_parent": "766dee7016902986bbf5e048e5e8f6edc2e932b0", "request_workflow_tree": "7b001c8520182a81d54ceb4b1874b138d7c4aeb5", "request_workflow_blob": "d5cb610b29686e0d4bfd50f32499ce4cb6a72c71", "request_workflow_count": "27", "request_implementation": "e0e6ab84f1f823c0dcbaecc3c2b80a806820f845", "request_implementation_tree": "0aed9e06c45442a33a69deab4e9185505beb1185", "request_implementation_parent": "556a157c43d7950f5749beb93b701cbe98ed59e3", "request_receipt": "03a8e320dd0030dc713ca25e72d44d87b1b06fe3", "request_receipt_parent": "e0e6ab84f1f823c0dcbaecc3c2b80a806820f845", "allocation_route": "598a57fe8418a18c3bf006b1668308943fd37df4", "allocation_route_tree": "aee27207ee76f3fc6253cb3b740eab4f3891c31b", "allocation_route_parent": "208552c3d990b44a04dbeb36c75ca61fa0a0260f", "allocation_workflow_tree": "5b627f11652604956208943637cbf1835f4758ec", "allocation_workflow_blob": "94a43d7055e4ecc28868a36cb3b329ad6192405e", "allocation_workflow_count": "25", "allocation_implementation": "9fb8fa3838b28ab54057b522879c94bd56d865f2", "allocation_implementation_tree": "f118c9a2233a8de79606f108d0ecb7b2c2db3eea", "allocation_implementation_parent": "598a57fe8418a18c3bf006b1668308943fd37df4", "allocation_receipt": "0cc59dc872e74bb7b87042be7e092019987a79a5", "allocation_receipt_parent": "9fb8fa3838b28ab54057b522879c94bd56d865f2", "hardening_route": "c680aa3490b99a7863cb3efbf4662dc2b8597e1a", "hardening_route_tree": "75d90cdbf7087dd556f9067ecfca6485d1cb23dc", "hardening_route_parent": "0cc59dc872e74bb7b87042be7e092019987a79a5", "hardening_workflow_tree": "516f6f756836be58b1b1ea516f9e51367dc6391a", "hardening_workflow_blob": "51f0cfe9e9b57b966d108a1a76fc44cd31026349", "hardening_workflow_count": "26", "hardening_implementation": "824a60c2054f16a51710efe8a1c08746e7a2109e", "hardening_implementation_tree": "d21197d9907add4f66a0cea390627f1334b3942d", "hardening_implementation_parent": "c680aa3490b99a7863cb3efbf4662dc2b8597e1a", "hardening_receipt": "766dee7016902986bbf5e048e5e8f6edc2e932b0", "hardening_receipt_parent": "824a60c2054f16a51710efe8a1c08746e7a2109e"}

func TestEvent170V3ContractUsesCanonicalSnakeCase(t *testing.T) {
	for _, fields := range [][]string{event170V3ContractFields, event170V3PolicyFields, event170V3CheckpointFields} {
		for _, field := range fields {
			if field != strings.ToLower(field) {
				t.Fatal("noncanonical field")
			}
		}
	}
}

func event170V3OrderedTopLevelKeys(raw []byte, expected []string) bool {
	d := json.NewDecoder(strings.NewReader(string(raw)))
	first, err := d.Token()
	if err != nil || first != json.Delim('{') {
		return false
	}
	var got []string
	for d.More() {
		key, err := d.Token()
		if err != nil {
			return false
		}
		name, ok := key.(string)
		if !ok {
			return false
		}
		got = append(got, name)
		var value json.RawMessage
		if err := d.Decode(&value); err != nil {
			return false
		}
	}
	end, err := d.Token()
	if err != nil || end != json.Delim('}') || len(got) != len(expected) {
		return false
	}
	for index := range expected {
		if got[index] != expected[index] {
			return false
		}
	}
	return true
}

func event170V3OrderedObjectKeys(raw []byte, field string, expected []string) bool {
	var object map[string]json.RawMessage
	if json.Unmarshal(raw, &object) != nil {
		return false
	}
	value, ok := object[field]
	if !ok {
		return false
	}
	return event170V3OrderedTopLevelKeys(value, expected)
}

func assertEvent170V3TopologyObjects(t *testing.T, root string) {
	t.Helper()
	git := func(args ...string) string {
		out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("git %v: %v", args, err)
		}
		return strings.TrimSpace(string(out))
	}
	if git("rev-parse", "4d2ff8bf3cde59efc11e769a8e75be60130cc874") != "4d2ff8bf3cde59efc11e769a8e75be60130cc874" || git("rev-parse", "4d2ff8bf3cde59efc11e769a8e75be60130cc874^{tree}") != "ea086e6c3ef7d17b168b75a37cc48f1cc3814e11" || git("rev-parse", "4d2ff8bf3cde59efc11e769a8e75be60130cc874^") != "2cfa4f4abb9ff5b9c36c719989a314eeccfc3db7" || git("rev-parse", "4d2ff8bf3cde59efc11e769a8e75be60130cc874:.github/workflows") != "33e9a556742060e3705ece37d80e822dc3b58f22" || git("rev-parse", "4d2ff8bf3cde59efc11e769a8e75be60130cc874:.github/workflows/pr-event170-runtime-operational-execution-policy-change-review-v6-self-hosted-validation.yml") != "43506615d4d91de15a43cbcfa1f259576428f408" || len(event170V3GitLines(t, root, "ls-tree", "-r", "--name-only", "4d2ff8bf3cde59efc11e769a8e75be60130cc874", ".github/workflows")) != 30 {
		t.Fatal("R6 object resolution drifted")
	}
	m := event170V3Event169Topology
	for _, item := range []struct{ commit, tree, parent string }{{m["request_route"], m["request_route_tree"], m["request_route_parent"]}, {m["request_implementation"], m["request_implementation_tree"], m["request_implementation_parent"]}, {m["request_receipt"], "720d0a9a114c537e90414ee76f4cad24b58f285b", m["request_receipt_parent"]}, {m["allocation_route"], m["allocation_route_tree"], m["allocation_route_parent"]}, {m["allocation_implementation"], m["allocation_implementation_tree"], m["allocation_implementation_parent"]}, {m["allocation_receipt"], "c251087afc9ced2922b9581e3a8b2dffb0c52445", m["allocation_receipt_parent"]}, {m["hardening_route"], m["hardening_route_tree"], m["hardening_route_parent"]}, {m["hardening_implementation"], m["hardening_implementation_tree"], m["hardening_implementation_parent"]}, {m["hardening_receipt"], "0e0813c3ea17c6f231ddce91a94be12bb783bab3", m["hardening_receipt_parent"]}} {
		if git("rev-parse", item.commit+"^{tree}") != item.tree {
			t.Fatal("topology tree drifted")
		}
		if git("rev-parse", item.commit+"^{commit}") != item.commit {
			t.Fatal("topology commit identity drifted")
		}
		if git("rev-parse", item.commit+"^") != item.parent {
			t.Fatal("topology parent drifted")
		}
	}
	for _, item := range []struct {
		commit, tree, blob, count string
		path                      string
	}{{m["request_route"], m["request_workflow_tree"], m["request_workflow_blob"], m["request_workflow_count"], ".github/workflows/pr-event169-runtime-operational-execution-policy-change-request-self-hosted-validation.yml"}, {m["allocation_route"], m["allocation_workflow_tree"], m["allocation_workflow_blob"], m["allocation_workflow_count"], ".github/workflows/pr-event169-allocation-governance-self-hosted-validation.yml"}, {m["hardening_route"], m["hardening_workflow_tree"], m["hardening_workflow_blob"], m["hardening_workflow_count"], ".github/workflows/pr-event169-allocation-receipt-descendant-hardening-self-hosted-validation.yml"}} {
		if git("rev-parse", item.commit+":.github/workflows") != item.tree || git("rev-parse", item.commit+":"+item.path) != item.blob {
			t.Fatal("topology workflow object drifted")
		}
		count, err := strconv.Atoi(item.count)
		if err != nil || len(event170V3GitLines(t, root, "ls-tree", "-r", "--name-only", item.commit, ".github/workflows")) != count {
			t.Fatal("workflow count drifted")
		}
	}
}
