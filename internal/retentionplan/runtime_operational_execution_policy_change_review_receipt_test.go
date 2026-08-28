package retentionplan

import (
	"bytes"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

const event170V3ReceiptPath = "config/event170-runtime-operational-execution-policy-change-review-validation-receipt.json"

type event170V3Receipt struct {
	SchemaVersion                                          string                     `json:"schema_version"`
	Event                                                  int                        `json:"event"`
	ParentEvent                                            int                        `json:"parent_event"`
	Scope                                                  string                     `json:"scope"`
	DevelopmentOnly                                        bool                       `json:"development_only"`
	PlanningOnly                                           bool                       `json:"planning_only"`
	ProductionScopeIncluded                                bool                       `json:"production_scope_included"`
	Status                                                 string                     `json:"status"`
	NonSelfValidatingReceipt                               bool                       `json:"non_self_validating_receipt"`
	ImplementationValidationCompletedBeforeReceiptCreation bool                       `json:"implementation_validation_completed_before_receipt_creation"`
	ReceiptCommitValidatesItself                           bool                       `json:"receipt_commit_validates_itself"`
	ReceiptContainingHeadRequiresIndependentRevalidation   bool                       `json:"receipt_containing_head_requires_independent_revalidation"`
	ImplementationValidationHead                           string                     `json:"implementation_validation_head"`
	ImplementationTreeSHA                                  string                     `json:"implementation_tree_sha"`
	RoutingBaseHead                                        string                     `json:"routing_base_head"`
	WorkflowTreeSHA                                        string                     `json:"workflow_tree_sha"`
	ImplementationValidationRun                            map[string]json.RawMessage `json:"implementation_validation_run"`
	ValidationLanes                                        map[string]json.RawMessage `json:"validation_lanes"`
	BoundFiles                                             map[string]struct {
		GitBlobSHA string `json:"git_blob_sha"`
	} `json:"bound_files"`
	ReceiptBinding           map[string]json.RawMessage   `json:"receipt_binding"`
	SafetyBoundary           map[string]bool              `json:"safety_boundary"`
	ImmutableEvidence        map[string]map[string]string `json:"immutable_evidence"`
	UpstreamRunBindings      map[string]map[string]string `json:"upstream_run_bindings"`
	Event169TopologyBindings map[string]string            `json:"event169_topology_bindings"`
}

func decodeEvent170V3Receipt(raw []byte) (event170V3Receipt, error) {
	var receipt event170V3Receipt
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&receipt); err != nil {
		return event170V3Receipt{}, err
	}
	if err := requireJSONEOF(decoder); err != nil {
		return event170V3Receipt{}, err
	}
	return receipt, nil
}

func TestEvent170ReceiptStrictDecoderAllowsBoundPathsAndRejectsUnknownFields(t *testing.T) {
	valid := []byte(`{"bound_files":{"config/example.json":{"git_blob_sha":"abc"}}}`)
	if _, err := decodeEvent170V3Receipt(valid); err != nil {
		t.Fatalf("strict decoder rejected a bound path key: %v", err)
	}
	for name, raw := range map[string][]byte{
		"unknown top-level field":  []byte(`{"unknown":true}`),
		"unknown bound-file field": []byte(`{"bound_files":{"config/example.json":{"git_blob_sha":"abc","unknown":true}}}`),
		"trailing value":           []byte(`{} {}`),
	} {
		t.Run(name, func(t *testing.T) {
			if _, err := decodeEvent170V3Receipt(raw); err == nil {
				t.Fatal("strict decoder accepted non-canonical receipt JSON")
			}
		})
	}
}

func TestEvent170RuntimeOperationalExecutionPolicyChangeReviewOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	head := event170V3Git(t, root, "rev-parse", "HEAD")
	_, trackedErr := exec.Command("git", "-C", root, "cat-file", "-e", head+":"+event170V3ReceiptPath).CombinedOutput()
	path := filepath.Join(root, filepath.FromSlash(event170V3ReceiptPath))
	if _, err := os.Stat(path); os.IsNotExist(err) {
		if trackedErr == nil {
			t.Fatal("receipt is tracked but absent")
		}
		assertEvent170V3ImplementationTopology(t, root, head)
		return
	} else if err != nil {
		t.Fatal(err)
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if err := preflightEvent169ReceiptJSON(raw); err != nil {
		t.Fatalf("receipt duplicate/EOF preflight: %v", err)
	}
	receipt, err := decodeEvent170V3Receipt(raw)
	if err != nil {
		t.Fatalf("receipt strict decode: %v", err)
	}
	var object map[string]json.RawMessage
	if err := json.Unmarshal(raw, &object); err != nil || !exactJSONKeys(object, event170V3ReceiptFields) {
		t.Fatal("receipt top-level keys drifted")
	}
	if !event170V3OrderedTopLevelKeys(raw, event170V3ReceiptFields) {
		t.Fatal("receipt top-level key order drifted")
	}
	if !event170V3OrderedObjectKeys(raw, "event169_topology_bindings", event170V3Event169TopologyFields) || !exactStringMap(receipt.Event169TopologyBindings, event170V3Event169Topology) {
		t.Fatal("receipt Event169 topology evidence drifted")
	}
	for _, item := range []struct {
		name string
		keys []string
	}{{"implementation_validation_run", event170V3ReceiptRunFields}, {"validation_lanes", event170V3ReceiptLaneFields}, {"receipt_binding", event170V3ReceiptBindingFields}, {"safety_boundary", event170V3SafetyFields}, {"immutable_evidence", event170V3ImmutableEvidenceGroups}, {"upstream_run_bindings", event170V3UpstreamRunGroups}, {"bound_files", event170V3BoundPaths}} {
		if !event170V3OrderedObjectKeys(raw, item.name, item.keys) {
			t.Fatalf("receipt nested key order drifted: %s", item.name)
		}
	}
	if !event170V3BoundValueOrder(raw) || !event170V3NestedStringMapOrder(raw, "immutable_evidence", event170V3ImmutableEvidenceFields) || !event170V3NestedStringMapOrder(raw, "upstream_run_bindings", event170V3UpstreamRunFields) {
		t.Fatal("receipt nested value order drifted")
	}
	if receipt.SchemaVersion != "modops.event170-runtime-operational-execution-policy-change-review-validation-receipt.v4" || receipt.Event != 170 || receipt.ParentEvent != 169 || receipt.Scope != "DEVELOPMENT_ONLY_RUNTIME_OPERATIONAL_EXECUTION_POLICY_CHANGE_REVIEW" || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceiptCreation || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentRevalidation || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" {
		t.Fatal("receipt typed authority drifted")
	}
	if !exactJSONKeys(receipt.ImplementationValidationRun, event170V3ReceiptRunFields) || !exactJSONKeys(receipt.ValidationLanes, event170V3ReceiptLaneFields) || !exactJSONKeys(receipt.ReceiptBinding, event170V3ReceiptBindingFields) || len(receipt.BoundFiles) != 7 {
		t.Fatal("receipt nested schema drifted")
	}
	if !exactEvent170V3MapKeys(receipt.BoundFiles, event170V3BoundPaths) || !exactEvent170V3MapKeys(receipt.SafetyBoundary, event170V3SafetyFields) {
		t.Fatal("receipt bound paths or safety fields drifted")
	}
	for name, open := range receipt.SafetyBoundary {
		if open {
			t.Fatalf("receipt opens safety boundary %s", name)
		}
	}
	introduced := event170V3GitLines(t, root, "log", "--format=%H", "--", event170V3ReceiptPath)
	if len(introduced) != 1 {
		t.Fatal("receipt must be immutable and introduced once")
	}
	receiptCommit := introduced[0]
	parent := event170V3Git(t, root, "rev-parse", receiptCommit+"^")
	routing := event170V3Git(t, root, "rev-parse", parent+"^")
	if len(strings.Fields(event170V3Git(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))) != 2 || len(strings.Fields(event170V3Git(t, root, "rev-list", "--parents", "-n", "1", parent))) != 2 || event170V3Git(t, root, "rev-parse", parent+"^") != routing {
		t.Fatal("V3/I3 parent cardinality drifted")
	}
	if receipt.ImplementationValidationHead != parent || receipt.RoutingBaseHead != routing {
		t.Fatal("receipt introduction must directly descend from I3")
	}
	if changed := event170V3GitLines(t, root, "diff", "--name-only", routing+"..."+parent); len(changed) != 7 {
		t.Fatal("I3 implementation delta drifted")
	}
	if receipt.ImplementationTreeSHA != event170V3Git(t, root, "rev-parse", parent+"^{tree}") || routing != "4d2ff8bf3cde59efc11e769a8e75be60130cc874" || event170V3Git(t, root, "rev-parse", routing+"^{tree}") != "ea086e6c3ef7d17b168b75a37cc48f1cc3814e11" || event170V3Git(t, root, "rev-parse", routing+"^") != "2cfa4f4abb9ff5b9c36c719989a314eeccfc3db7" {
		t.Fatal("receipt implementation tree or C ancestry drifted")
	}
	if changed := event170V3GitLines(t, root, "diff", "--name-only", parent+".."+receiptCommit); len(changed) != 1 || changed[0] != event170V3ReceiptPath {
		t.Fatal("receipt head must be receipt-only")
	}
	event170V3Git(t, root, "merge-base", "--is-ancestor", receiptCommit, head)
	if event170V3Git(t, root, "rev-parse", head+":"+event170V3ReceiptPath) != event170V3Git(t, root, "rev-parse", receiptCommit+":"+event170V3ReceiptPath) {
		t.Fatal("receipt bytes changed after immutable introduction")
	}
	for _, revision := range []string{routing, parent, receiptCommit} {
		if receipt.WorkflowTreeSHA != event170V3Git(t, root, "rev-parse", revision+":.github/workflows") {
			t.Fatal("R3/I3/V3 workflow tree drifted")
		}
	}
	if receipt.WorkflowTreeSHA != "33e9a556742060e3705ece37d80e822dc3b58f22" || event170V3Git(t, root, "rev-parse", routing+":.github/workflows/pr-event170-runtime-operational-execution-policy-change-review-v6-self-hosted-validation.yml") != "43506615d4d91de15a43cbcfa1f259576428f408" {
		t.Fatal("R3 workflow binding drifted")
	}
	for bindingPath, binding := range receipt.BoundFiles {
		if event170V3Git(t, root, "rev-parse", parent+":"+bindingPath) != binding.GitBlobSHA {
			t.Fatalf("receipt bound file drifted %s", bindingPath)
		}
	}
	if string(receipt.ValidationLanes["windows_race"]) != `"DEFERRED_NO_GCC"` || string(receipt.ValidationLanes["windows_race_tests_executed"]) != "false" || string(receipt.ValidationLanes["windows_race_pass_claimed"]) != "false" {
		t.Fatal("receipt race evidence is not truthful")
	}
	for lane, value := range receipt.ValidationLanes {
		if lane != "windows_race" && lane != "windows_race_tests_executed" && lane != "windows_race_pass_claimed" && string(value) != `"PASS"` {
			t.Fatalf("receipt lane %s is not PASS", lane)
		}
	}
	if string(receipt.ReceiptBinding["receipt_path"]) != `"config/event170-runtime-operational-execution-policy-change-review-validation-receipt.json"` || string(receipt.ReceiptBinding["receipt_may_not_bind_itself"]) != "true" || string(receipt.ReceiptBinding["implementation_evidence_is_bound_to_pre_receipt_head"]) != "true" || string(receipt.ReceiptBinding["independent_receipt_head_revalidation_required"]) != "true" {
		t.Fatal("receipt is self-validating or its binding drifted")
	}
	var run struct {
		WorkflowRunID     int64  `json:"workflow_run_id"`
		PullRequestNumber int64  `json:"pull_request_number"`
		ExactJob          int64  `json:"exact_head_quality_job_id"`
		ReproJob          int64  `json:"reproducible_windows_and_hardware_job_id"`
		CodeQLJob         int64  `json:"codeql_self_hosted_job_id"`
		All               string `json:"all_required_jobs"`
	}
	if err := json.Unmarshal(mustJSON(t, receipt.ImplementationValidationRun), &run); err != nil || run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactJob <= 0 || run.ReproJob <= 0 || run.CodeQLJob <= 0 || run.All != "PASS" {
		t.Fatal("receipt run evidence is incomplete")
	}
	for _, upstream := range []int64{33178502168, 33179493917, 33172848637, 33173398342, 33161648719, 33162473631, 33150475397, 33151329950, 33154889354, 33155532840} {
		if run.WorkflowRunID == upstream {
			t.Fatal("receipt must use its own future run")
		}
	}
	for _, upstream := range []int64{98873294725, 98873641588, 98873641650, 98876709666, 98877041021, 98877041180, 98853998970, 98854326942, 98854326972, 98855823342, 98856154789, 98856154580, 98817285724, 98817658280, 98817658165, 98819976900, 98820967826, 98820967830, 98781035925, 98781645501, 98781645532, 98783761731, 98784060018, 98784060060, 98795200433, 98795492352, 98795492373, 98797283052, 98797578133, 98797578182} {
		if run.ExactJob == upstream || run.ReproJob == upstream || run.CodeQLJob == upstream {
			t.Fatal("receipt must use its own future job IDs")
		}
	}
	if len(receipt.ImmutableEvidence) != len(event170V3ImmutableEvidence) || len(receipt.UpstreamRunBindings) != len(event170V3UpstreamRuns) {
		t.Fatal("immutable evidence group set drifted")
	}
	for name, want := range event170V3ImmutableEvidence {
		got, ok := receipt.ImmutableEvidence[name]
		if !ok || !exactStringMap(got, want) {
			t.Fatalf("immutable receipt evidence %s drifted", name)
		}
	}
	for name, want := range event170V3UpstreamRuns {
		if got, ok := receipt.UpstreamRunBindings[name]; !ok || !exactStringMap(got, want) {
			t.Fatalf("upstream receipt run evidence %s drifted", name)
		}
	}
}

func mustJSON(t *testing.T, value map[string]json.RawMessage) []byte {
	t.Helper()
	raw, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}
func exactStringMap(got, want map[string]string) bool {
	if len(got) != len(want) {
		return false
	}
	for key, value := range want {
		if got[key] != value {
			return false
		}
	}
	return true
}
func exactEvent170V3MapKeys[T any](got map[string]T, expected []string) bool {
	if len(got) != len(expected) {
		return false
	}
	for _, key := range expected {
		if _, ok := got[key]; !ok {
			return false
		}
	}
	return true
}

func event170V3BoundValueOrder(raw []byte) bool {
	return event170V3BoundValueOrderFor(raw, event170V3BoundPaths)
}

func event170V3BoundValueOrderFor(raw []byte, paths []string) bool {
	var root map[string]json.RawMessage
	if json.Unmarshal(raw, &root) != nil {
		return false
	}
	var bound map[string]json.RawMessage
	if json.Unmarshal(root["bound_files"], &bound) != nil {
		return false
	}
	for _, path := range paths {
		if !event170V3OrderedTopLevelKeys(bound[path], []string{"git_blob_sha"}) {
			return false
		}
	}
	return true
}

func event170V3NestedStringMapOrder(raw []byte, field string, keys []string) bool {
	var root map[string]json.RawMessage
	if json.Unmarshal(raw, &root) != nil {
		return false
	}
	var values map[string]json.RawMessage
	if json.Unmarshal(root[field], &values) != nil {
		return false
	}
	for _, value := range values {
		if !event170V3OrderedTopLevelKeys(value, keys) {
			return false
		}
	}
	return true
}

func assertEvent170V3ImplementationTopology(t *testing.T, root, head string) {
	t.Helper()
	routing := event170V3Git(t, root, "rev-parse", "HEAD^")
	if len(strings.Fields(event170V3Git(t, root, "rev-list", "--parents", "-n", "1", head))) != 2 {
		t.Fatal("I3 must have exactly one R3 parent")
	}
	if routing != "4d2ff8bf3cde59efc11e769a8e75be60130cc874" || event170V3Git(t, root, "rev-parse", routing+"^{tree}") != "ea086e6c3ef7d17b168b75a37cc48f1cc3814e11" || event170V3Git(t, root, "rev-parse", routing+"^") != "2cfa4f4abb9ff5b9c36c719989a314eeccfc3db7" || event170V3Git(t, root, "rev-parse", routing+":.github/workflows") != "33e9a556742060e3705ece37d80e822dc3b58f22" || event170V3Git(t, root, "rev-parse", routing+":.github/workflows/pr-event170-runtime-operational-execution-policy-change-review-v6-self-hosted-validation.yml") != "43506615d4d91de15a43cbcfa1f259576428f408" {
		t.Fatal("I6 locked R6 identity drifted")
	}
	if event170V3Git(t, root, "rev-parse", routing+":.github/workflows") != event170V3Git(t, root, "rev-parse", "HEAD:.github/workflows") {
		t.Fatal("R3/I3 workflow tree drifted")
	}
	changed := event170V3GitLines(t, root, "diff", "--name-only", routing+"..."+head)
	if len(changed) != 7 {
		t.Fatal("I3 must contain exactly seven implementation paths")
	}
	for _, want := range event170V3BoundPaths {
		if !containsEvent170V3(changed, want) {
			t.Fatalf("I3 missing %s", want)
		}
	}
}

func event170V3Git(t *testing.T, root string, args ...string) string {
	t.Helper()
	return strings.TrimSpace(string(event170V3GitBytes(t, root, args...)))
}
func event170V3GitLines(t *testing.T, root string, args ...string) []string {
	t.Helper()
	value := event170V3Git(t, root, args...)
	if value == "" {
		return nil
	}
	return strings.Split(value, "\n")
}
func event170V3GitBytes(t *testing.T, root string, args ...string) []byte {
	t.Helper()
	out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %v: %s", args, err, out)
	}
	return out
}
func containsEvent170V3(values []string, want string) bool {
	for _, value := range values {
		if value == want {
			return true
		}
	}
	return false
}

var event170V3BoundPaths = []string{"config/event170-runtime-operational-execution-policy-change-review-contract.json", "config/event170-runtime-operational-execution-policy-change-review-policy.json", "internal/retentionplan/runtime_operational_execution_policy_change_review.go", "internal/retentionplan/runtime_operational_execution_policy_change_review_test.go", "internal/retentionplan/runtime_operational_execution_policy_change_review_contract_test.go", "internal/retentionplan/runtime_operational_execution_policy_change_review_receipt_test.go", "validation/checkpoints/event170-runtime-operational-execution-policy-change-review-v1.json"}
var event170V3ReceiptFields = []string{"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included", "status", "non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation", "implementation_validation_head", "implementation_tree_sha", "routing_base_head", "workflow_tree_sha", "implementation_validation_run", "validation_lanes", "bound_files", "receipt_binding", "safety_boundary", "immutable_evidence", "upstream_run_bindings", "event169_topology_bindings"}
var event170V3ReceiptRunFields = []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id", "all_required_jobs"}
var event170V3ReceiptLaneFields = []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event170_policy_change_review", "event169_continuity", "go_vet", "windows_race", "windows_race_tests_executed", "windows_race_pass_claimed", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"}
var event170V3ReceiptBindingFields = []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"}
var event170V3ImmutableEvidenceFields = []string{"commit", "tree", "blob", "bytes", "sha256"}
var event170V3ImmutableEvidenceGroups = []string{"c_hardening", "q_allocation", "event169_request", "event169_allocation", "event169_hardening"}
var event170V3UpstreamRunFields = []string{"run", "exact_job", "repro_job", "codeql_job"}
var event170V3UpstreamRunGroups = []string{"c_implementation", "c_receipt_head", "q_implementation", "q_receipt_head", "event169_request_implementation", "event169_request_receipt_head", "event169_allocation_implementation", "event169_allocation_receipt_head", "event169_hardening_implementation", "event169_hardening_receipt_head"}
var event170V3SafetyFields = []string{"game_mo2_filesystem_read_authorized", "filesystem_write_authorized", "provider_calls_authorized", "network_calls_authorized", "process_termination_authorized", "installation_authorized", "runtime_action_authorized", "runtime_operational_execution_authorized", "operational_capacity_consumption_authorized", "cloud_automatic_invocation", "source_promotion_to_main_authorized", "production_merge_authorized", "public_snapshot_authorized", "automatic_mod_deletion_authorized"}
var event170V3ImmutableEvidence = map[string]map[string]string{
	"c_hardening":         {"commit": "2cfa4f4abb9ff5b9c36c719989a314eeccfc3db7", "tree": "3c404df9a063ca248caf1bd22ba3e9db7fe8a343", "blob": "c4dd2dd91004ef7d6f492c687c97cc345be6d463", "bytes": "4911", "sha256": "e9d660908e5e2db8dfe7e04ff6a1da3fb3f19e23ccd6fb3aec6a900ea277c153"},
	"q_allocation":        {"commit": "121ed551587a553db0589a78e2afb5694687af23", "tree": "bd0428bcb6afb5db98b2df95a47c27122beecf46", "blob": "f2fa83b7d893327188be695bcf500110f3980903", "bytes": "3881", "sha256": "6db693d83528f6a96afbb814f61c7c3ab4ef0793a7828a4335bafbe26131dc6b"},
	"event169_request":    {"commit": "03a8e320dd0030dc713ca25e72d44d87b1b06fe3", "tree": "720d0a9a114c537e90414ee76f4cad24b58f285b", "blob": "9f30beb9a25d4425b17aec01657e8fc2a19b8913", "bytes": "9172", "sha256": "2c36e6ab37f1ae5043f4d18b6c75770751f4db08f411870075dd8a7fa40349f4"},
	"event169_allocation": {"commit": "0cc59dc872e74bb7b87042be7e092019987a79a5", "tree": "c251087afc9ced2922b9581e3a8b2dffb0c52445", "blob": "35c04701a751bd05b895dbc4c3391da29d351b8b", "bytes": "3671", "sha256": "d312b057c730c056f45b2d3ed3ecc86fca4363512a3396af2dfcac49033438a1"},
	"event169_hardening":  {"commit": "766dee7016902986bbf5e048e5e8f6edc2e932b0", "tree": "0e0813c3ea17c6f231ddce91a94be12bb783bab3", "blob": "5e0150e787105d2c95786f69aeb588a46a8c8d60", "bytes": "4229", "sha256": "db5058eb5b8edc843e77f2168f929aab03b7b03577b040197844a02c01b53876"},
}
var event170V3UpstreamRuns = map[string]map[string]string{
	"c_implementation": {"run": "33178502168", "exact_job": "98873294725", "repro_job": "98873641588", "codeql_job": "98873641650"}, "c_receipt_head": {"run": "33179493917", "exact_job": "98876709666", "repro_job": "98877041021", "codeql_job": "98877041180"},
	"q_implementation": {"run": "33172848637", "exact_job": "98853998970", "repro_job": "98854326942", "codeql_job": "98854326972"}, "q_receipt_head": {"run": "33173398342", "exact_job": "98855823342", "repro_job": "98856154789", "codeql_job": "98856154580"},
	"event169_request_implementation": {"run": "33161648719", "exact_job": "98817285724", "repro_job": "98817658280", "codeql_job": "98817658165"}, "event169_request_receipt_head": {"run": "33162473631", "exact_job": "98819976900", "repro_job": "98820967826", "codeql_job": "98820967830"},
	"event169_allocation_implementation": {"run": "33150475397", "exact_job": "98781035925", "repro_job": "98781645501", "codeql_job": "98781645532"}, "event169_allocation_receipt_head": {"run": "33151329950", "exact_job": "98783761731", "repro_job": "98784060018", "codeql_job": "98784060060"},
	"event169_hardening_implementation": {"run": "33154889354", "exact_job": "98795200433", "repro_job": "98795492352", "codeql_job": "98795492373"}, "event169_hardening_receipt_head": {"run": "33155532840", "exact_job": "98797283052", "repro_job": "98797578133", "codeql_job": "98797578182"},
}
