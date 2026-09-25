package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/jsonx"
)

const documentationLightweightV1ContractPath = "config/post-event181-documentation-lightweight-v1-contract.json"
const documentationLightweightV1RegistryPath = "config/project-event-registry.json"
const documentationLightweightV1RegistrySHA256 = "53EFDD28FE0E130FF794AC5470FA9346EEC69816C47F5035558CB00EEFB054F9"
const documentationLightweightV1MaxBytes int64 = 64 << 10

var (
	errDocumentationLightweightV1Shape    = errors.New("documentation contract shape rejected")
	errDocumentationLightweightV1Policy   = errors.New("documentation policy rejected")
	errDocumentationLightweightV1Hash     = errors.New("documentation hash rejected")
	errDocumentationLightweightV1Size     = errors.New("documentation size rejected")
	errDocumentationLightweightV1Archive  = errors.New("documentation archive rejected")
	errDocumentationLightweightV1Marker   = errors.New("documentation marker rejected")
	errDocumentationLightweightV1Registry = errors.New("documentation registry rejected")
)

type documentationLightweightV1Identity struct {
	SHA256 string
	Size   int64
}

type documentationLightweightV1ArchiveRecord struct {
	Path              string
	Predecessor       string
	PredecessorSHA256 string
}

// Expected byte identities are frozen separately from the contract. AGENTS also
// includes the subsequent owner-requested maintenance and execution policy.
var documentationLightweightV1ExpectedDocuments = map[string]documentationLightweightV1Identity{
	"AGENTS.md":                               {"4A6A458B3DE20EAB79E2AF1AEA1AE218AF1FA2BD059D0A1107115661A295C13C", 6525},
	".codex/AGENTS.md":                        {"E268FCB45F575AA4D6C9B274D2826DB70B013158D8BD061E3BD2EC05D37AE4B5", 1934},
	"docs/PROJECT_GOVERNANCE.md":              {"96B30A87A9D6B7A8497EDA77110C2FA6CD8F6443A440B5C10A7B5C9B633F5ECF", 13659},
	"README.md":                               {"E48772F8151E77CB68EF95BD06F1403E328A7513F38286A1C5AE31F5B53286B5", 1563},
	"README-zh-TW.md":                         {"6E2E716A5BEBD2540DF7B63EF34BB340248D53B7A7D4AF7984BC71D3EA424FA9", 1360},
	"packaging/README.md":                     {"3ADEFA6F4E9F13C6A4492E9D4E899ED7C6C1D889198D312E5DBEBB4883368CB2", 590},
	"docs/history/README-zh-TW-rc-history.md": {"901142EC40D87FC09611A162044A9F7773F4E02003BFDFE95E0B2C00D542F2A6", 7075},
	"CONTRIBUTING.md":                         {"0E970AC90C53AE24B0B9DF72A707820F972ABA02211587EC3D9FD30CF47548AD", 2112},
	"SECURITY.md":                             {"58D50ED23AD51DFACCFA781D1CD69AE666573F6AFA781B59714E010219583CFB", 1846},
	"docs/SELF-HOSTED-RUNNER-WINDOWS-DEVELOPMENT.md": {"B9198C22C21A14373007FB35C1E00D55CC1572CEDEB15E04241CED873C51E8B8", 2107},
	"docs/PROVIDER-ROUTING.md":                       {"65B49AE27114C391FE167ABC6241A5F252E2066CF831230BA6915D4FA586EC08", 1907},
	"docs/SUPERVISOR-PIPELINE.md":                    {"6D8BCD74B85AF3FBF949562CDC331932085C0F6BAAD1CB7E9A5AB691AE1CF9D2", 1975},
}

var documentationLightweightV1Archive = documentationLightweightV1ArchiveRecord{
	Path: "docs/history/README-zh-TW-rc-history.md", Predecessor: "PREDECESSOR_CHINESE_README", PredecessorSHA256: "901142EC40D87FC09611A162044A9F7773F4E02003BFDFE95E0B2C00D542F2A6",
}

var documentationLightweightV1SafetyKeys = []string{
	"automatic_mod_deletion_authorized", "cloud_automatic_invocation_authorized", "config_or_driver_write_authorized", "event182_authorized", "filesystem_mutation_authorized", "formal_profile_write_authorized", "game_or_mo2_access_authorized", "game_or_mo2_execution_authorized", "installation_authorized", "loot_or_load_order_apply_authorized", "mod_activation_authorized", "operational_capacity_consumption_authorized", "process_termination_authorized", "production_merge_authorized", "public_release_authorized", "runtime_action_authorized", "runtime_capture_authorized", "runtime_input_authorized", "runtime_launch_authorized", "runtime_operational_execution_authorized", "save_or_cosave_write_authorized", "shader_or_postprocess_injection_authorized", "skse_launch_authorized", "source_promotion_authorized",
}

var documentationLightweightV1ExpectedMarkers = map[string][]string{
	"AGENTS.md":                               {"Effective Runtime Authority = Historical Capability ∩ Active Policy Ceiling", "CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE", "Event90 bounded repository-only development actions", "ASTRA primary agent only; Subagent delegation is disabled"},
	".codex/AGENTS.md":                        {"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE", "Event90 repository work remains outside that runtime boundary"},
	"docs/PROJECT_GOVERNANCE.md":              {"BEGIN MACHINE-READABLE EVENT REGISTRY MIRROR", "next_unallocated_event=182", "CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE", "Event90 bounded source edits"},
	"README.md":                               {"runtime safety-boundary flags are currently all false", "not a qualified production release"},
	"README-zh-TW.md":                         {"全部為 false", "不是已取得正式資格的生產版本"},
	"packaging/README.md":                     {"historical packaging description", "not a current installation instruction or authorization"},
	"docs/history/README-zh-TW-rc-history.md": {"TW v4.5.0 RC12 DEV3", "CLOUD_AUTOMATIC_INVOCATION=false"},
	"CONTRIBUTING.md":                         {"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE", "Event90 permits bounded repository development"},
	"SECURITY.md":                             {"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE", "Event90 permits bounded repository development"},
	"docs/SELF-HOSTED-RUNNER-WINDOWS-DEVELOPMENT.md": {"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE", "Event90 permits bounded repository development"},
	"docs/PROVIDER-ROUTING.md":                       {"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE", "this page neither selects providers nor prohibits all development-model use"},
	"docs/SUPERVISOR-PIPELINE.md":                    {"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE", "does not configure the coding-agent harness"},
}

type documentationLightweightV1Contract struct {
	SchemaVersion   string                                `json:"schema_version"`
	Scope           string                                `json:"scope"`
	Status          string                                `json:"status"`
	Qualification   bool                                  `json:"qualification"`
	DevelopmentOnly bool                                  `json:"development_only"`
	Event90         bool                                  `json:"event90_development_repository_actions_authorized"`
	Consumes        bool                                  `json:"consumes_event_identity"`
	Runtime         bool                                  `json:"runtime_authorization"`
	Receipt         bool                                  `json:"receipt_creation_in_scope"`
	Topology        bool                                  `json:"topology_validation_in_scope"`
	Promote         bool                                  `json:"source_promotion_authorized"`
	Merge           bool                                  `json:"production_merge_authorized"`
	Release         bool                                  `json:"public_release_authorized"`
	Historical      bool                                  `json:"historical_capability_reference_only"`
	Active          bool                                  `json:"active_policy_is_current_runtime_authority"`
	Authority       string                                `json:"current_effective_runtime_authority"`
	Event182        bool                                  `json:"event182_authorized"`
	Registry        documentationLightweightV1Registry    `json:"active_registry"`
	Safety          map[string]bool                       `json:"runtime_safety_boundary"`
	Ledger          documentationLightweightV1Ledger      `json:"unchanged_source_ledger"`
	Documents       []documentationLightweightV1Document  `json:"documents"`
	Archive         documentationLightweightV1ArchiveJSON `json:"byte_identical_archive"`
	Markers         map[string][]string                   `json:"required_markers"`
}
type documentationLightweightV1Registry struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
}
type documentationLightweightV1Ledger struct {
	Path            string `json:"path"`
	SHA256          string `json:"sha256"`
	Disclosed       bool   `json:"pre_existing_mismatch_disclosed"`
	NotArchival     bool   `json:"ledger_is_not_definitely_archival"`
	CompleteClosure bool   `json:"complete_dynamic_consumer_closure_claimed"`
}
type documentationLightweightV1Document struct {
	Path   string `json:"path"`
	SHA256 string `json:"sha256"`
	Size   int64  `json:"size"`
}
type documentationLightweightV1ArchiveJSON struct {
	Path     string `json:"archive_path"`
	Identity string `json:"predecessor_identity"`
	SHA256   string `json:"predecessor_sha256"`
}

func TestPostEvent181DocumentationLightweightV1ContractAndDocuments(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	if err := validateDocumentationLightweightV1(root, filepath.Join(root, filepath.FromSlash(documentationLightweightV1ContractPath))); err != nil {
		t.Fatal(err)
	}
}

func TestPostEvent181DocumentationLightweightV1RejectsIsolatedDrift(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	cases := []struct {
		name   string
		want   error
		mutate func(*testing.T, string, string)
	}{
		{"malformed", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) { replaceFixture(t, c, "{", "!") }},
		{"duplicate", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"schema_version":`, `"Schema_Version":"duplicate","schema_version":`)
		}},
		{"policy drift", errDocumentationLightweightV1Policy, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"current_effective_runtime_authority": "ALL_FALSE"`, `"current_effective_runtime_authority": "OTHER"`)
		}},
		{"null boolean", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"runtime_authorization": false`, `"runtime_authorization": null`)
		}},
		{"qualification null", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"qualification": false`, `"qualification": null`)
		}},
		{"qualification true", errDocumentationLightweightV1Policy, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"qualification": false`, `"qualification": true`)
		}},
		{"missing field", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) { replaceFixture(t, c, "\n  \"event182_authorized\": false,", "") }},
		{"nested registry unknown", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"path": "config/project-event-registry.json"`, `"unexpected":false,"path": "config/project-event-registry.json"`)
		}},
		{"nested registry null", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"path": "config/project-event-registry.json"`, `"path": null`)
		}},
		{"nested ledger unknown", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"pre_existing_mismatch_disclosed": true`, `"extra": false, "pre_existing_mismatch_disclosed": true`)
		}},
		{"nested archive missing", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"predecessor_identity":"PREDECESSOR_CHINESE_README",`, "")
		}},
		{"nested document unknown", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `{"path":"AGENTS.md",`, `{"unknown":false,"path":"AGENTS.md",`)
		}},
		{"quoted document size", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			size := documentationLightweightV1ExpectedDocuments["AGENTS.md"].Size
			replaceFixture(t, c, fmt.Sprintf(`"size":%d`, size), fmt.Sprintf(`"size":"%d"`, size))
		}},
		{"nested marker null", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"README.md":["runtime safety-boundary flags are currently all false","not a qualified production release"]`, `"README.md":null`)
		}},
		{"nested safety unknown", errDocumentationLightweightV1Shape, func(t *testing.T, _, c string) {
			replaceFixture(t, c, `"automatic_mod_deletion_authorized": false,`, `"unknown_safety":false,"automatic_mod_deletion_authorized": false,`)
		}},
		{"hash drift", errDocumentationLightweightV1Hash, func(t *testing.T, r, _ string) {
			p := filepath.Join(r, "AGENTS.md")
			b := readDocumentationLightweightV1(t, p)
			b[0] ^= 1
			writeDocumentationLightweightV1(t, p, b)
		}},
		{"size drift", errDocumentationLightweightV1Size, func(t *testing.T, r, _ string) {
			p := filepath.Join(r, "README.md")
			writeDocumentationLightweightV1(t, p, append(readDocumentationLightweightV1(t, p), 'x'))
		}},
		{"archive drift", errDocumentationLightweightV1Archive, func(t *testing.T, r, _ string) {
			p := filepath.Join(r, filepath.FromSlash(documentationLightweightV1Archive.Path))
			writeDocumentationLightweightV1(t, p, append(readDocumentationLightweightV1(t, p), 'x'))
		}},
		{"registry drift", errDocumentationLightweightV1Registry, func(t *testing.T, r, _ string) {
			replaceFixture(t, filepath.Join(r, filepath.FromSlash(documentationLightweightV1RegistryPath)), `"runtime_launch_authorized": false`, `"runtime_launch_authorized": true`)
		}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			fixture := documentationLightweightV1Fixture(t, root)
			contract := filepath.Join(fixture, filepath.FromSlash(documentationLightweightV1ContractPath))
			if err := validateDocumentationLightweightV1(fixture, contract); err != nil {
				t.Fatalf("clean baseline rejected: %v", err)
			}
			tc.mutate(t, fixture, contract)
			if err := validateDocumentationLightweightV1(fixture, contract); !errors.Is(err, tc.want) {
				t.Fatalf("rejection = %v, want %v", err, tc.want)
			}
		})
	}
}

func TestPostEvent181DocumentationLightweightV1MarkerHelper(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	cases := []struct {
		name   string
		path   string
		marker string
	}{
		{"provider-context", "docs/PROVIDER-ROUTING.md", "this page neither selects providers nor prohibits all development-model use"},
		{"astra-only", "AGENTS.md", "ASTRA primary agent only; Subagent delegation is disabled"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			original := readDocumentationLightweightV1(t, filepath.Join(root, filepath.FromSlash(tc.path)))
			if err := documentationLightweightV1ValidateMarkers(tc.path, original); err != nil {
				t.Fatal(err)
			}
			mutated := []byte(strings.Replace(string(original), tc.marker, "marker removed", 1))
			if string(mutated) == string(original) || !strings.Contains(string(original), tc.marker) {
				t.Fatal("marker fixture mutation did not change the required bytes")
			}
			if err := documentationLightweightV1ValidateMarkers(tc.path, mutated); !errors.Is(err, errDocumentationLightweightV1Marker) {
				t.Fatalf("marker rejection = %v", err)
			}
		})
	}
}

func validateDocumentationLightweightV1(root, contractPath string) error {
	raw, err := jsonx.ReadFileBytes(contractPath, documentationLightweightV1MaxBytes)
	if err != nil {
		return fmt.Errorf("%w: contract read", errDocumentationLightweightV1Shape)
	}
	var shape map[string]json.RawMessage
	if err := jsonx.DecodeOneUnique(raw, &shape, true, true); err != nil {
		return fmt.Errorf("%w: contract decode", errDocumentationLightweightV1Shape)
	}
	if err := documentationLightweightV1ContractShape(shape); err != nil {
		return err
	}
	var c documentationLightweightV1Contract
	if err := jsonx.DecodeOneUnique(raw, &c, true, true); err != nil {
		return fmt.Errorf("%w: typed contract", errDocumentationLightweightV1Shape)
	}
	if c.SchemaVersion != "modops.post-event181-documentation-lightweight-contract.v1" || c.Scope != "EVENT90_DEVELOPMENT_ONLY_POST_EVENT181_DOCUMENTATION_LIGHTWEIGHT_V1" || c.Status != "CANONICAL_CANDIDATE_ONLY_NOT_QUALIFIED" || c.Qualification || !c.DevelopmentOnly || !c.Event90 || c.Consumes || c.Runtime || c.Receipt || c.Topology || c.Promote || c.Merge || c.Release || !c.Historical || !c.Active || c.Authority != "ALL_FALSE" || c.Event182 {
		return fmt.Errorf("%w: authority", errDocumentationLightweightV1Policy)
	}
	if c.Registry.Path != documentationLightweightV1RegistryPath || c.Registry.SHA256 != documentationLightweightV1RegistrySHA256 {
		return fmt.Errorf("%w: declaration", errDocumentationLightweightV1Registry)
	}
	if err := documentationLightweightV1AllFalse(c.Safety); err != nil {
		return err
	}
	if err := documentationLightweightV1RegistryBinding(root); err != nil {
		return err
	}
	if c.Ledger.Path != "SOURCE-SHA256SUMS.txt" || c.Ledger.SHA256 != "AECB0B14FBB3BD33B103ADEA1503FB9176BD20B78F9D5415D435791E520C853A" || !c.Ledger.Disclosed || !c.Ledger.NotArchival || c.Ledger.CompleteClosure {
		return fmt.Errorf("%w: ledger declaration", errDocumentationLightweightV1Policy)
	}
	ledger, err := jsonx.ReadFileBytes(filepath.Join(root, c.Ledger.Path), documentationLightweightV1MaxBytes)
	if err != nil || documentationLightweightV1SHA256(ledger) != c.Ledger.SHA256 {
		return fmt.Errorf("%w: ledger", errDocumentationLightweightV1Hash)
	}
	if len(c.Documents) != len(documentationLightweightV1ExpectedDocuments) || len(c.Markers) != len(documentationLightweightV1ExpectedDocuments) {
		return fmt.Errorf("%w: document count", errDocumentationLightweightV1Policy)
	}
	seen := map[string]bool{}
	for _, d := range c.Documents {
		expected, ok := documentationLightweightV1ExpectedDocuments[d.Path]
		if !ok || seen[d.Path] {
			return fmt.Errorf("%w: document path", errDocumentationLightweightV1Policy)
		}
		seen[d.Path] = true
		if d.SHA256 != expected.SHA256 {
			return fmt.Errorf("%w: declaration %s", errDocumentationLightweightV1Hash, d.Path)
		}
		if d.Size != expected.Size {
			return fmt.Errorf("%w: declaration %s", errDocumentationLightweightV1Size, d.Path)
		}
		if !documentationLightweightV1SameMarkers(c.Markers[d.Path], documentationLightweightV1ExpectedMarkers[d.Path]) {
			return fmt.Errorf("%w: marker declaration", errDocumentationLightweightV1Policy)
		}
		data, err := jsonx.ReadFileBytes(filepath.Join(root, filepath.FromSlash(d.Path)), documentationLightweightV1MaxBytes)
		if err != nil {
			return fmt.Errorf("%w: read", errDocumentationLightweightV1Hash)
		}
		if d.Path == documentationLightweightV1Archive.Path && (int64(len(data)) != expected.Size || documentationLightweightV1SHA256(data) != expected.SHA256) {
			return fmt.Errorf("%w: bytes", errDocumentationLightweightV1Archive)
		}
		if int64(len(data)) != expected.Size {
			return fmt.Errorf("%w: bytes %s", errDocumentationLightweightV1Size, d.Path)
		}
		if documentationLightweightV1SHA256(data) != expected.SHA256 {
			return fmt.Errorf("%w: bytes %s", errDocumentationLightweightV1Hash, d.Path)
		}
		if err := documentationLightweightV1ValidateMarkers(d.Path, data); err != nil {
			return err
		}
	}
	if len(seen) != len(documentationLightweightV1ExpectedDocuments) {
		return fmt.Errorf("%w: membership", errDocumentationLightweightV1Policy)
	}
	if c.Archive.Path != documentationLightweightV1Archive.Path || c.Archive.Identity != documentationLightweightV1Archive.Predecessor || c.Archive.SHA256 != documentationLightweightV1Archive.PredecessorSHA256 {
		return fmt.Errorf("%w: declaration", errDocumentationLightweightV1Archive)
	}
	archive, ok := documentationLightweightV1ExpectedDocuments[c.Archive.Path]
	if !ok || archive.SHA256 != c.Archive.SHA256 {
		return fmt.Errorf("%w: identity", errDocumentationLightweightV1Archive)
	}
	return nil
}

func documentationLightweightV1ValidateMarkers(path string, data []byte) error {
	for _, marker := range documentationLightweightV1ExpectedMarkers[path] {
		if !strings.Contains(string(data), marker) {
			return fmt.Errorf("%w: %s", errDocumentationLightweightV1Marker, path)
		}
	}
	return nil
}
func documentationLightweightV1ContractShape(v map[string]json.RawMessage) error {
	keys := []string{"schema_version", "scope", "status", "qualification", "development_only", "event90_development_repository_actions_authorized", "consumes_event_identity", "runtime_authorization", "receipt_creation_in_scope", "topology_validation_in_scope", "source_promotion_authorized", "production_merge_authorized", "public_release_authorized", "historical_capability_reference_only", "active_policy_is_current_runtime_authority", "current_effective_runtime_authority", "event182_authorized", "active_registry", "runtime_safety_boundary", "unchanged_source_ledger", "documents", "byte_identical_archive", "required_markers"}
	if err := documentationLightweightV1Exact(v, keys); err != nil {
		return err
	}
	for _, k := range []string{"schema_version", "scope", "status", "current_effective_runtime_authority"} {
		if err := documentationLightweightV1String(v[k]); err != nil {
			return err
		}
	}
	for _, k := range []string{"qualification", "development_only", "event90_development_repository_actions_authorized", "consumes_event_identity", "runtime_authorization", "receipt_creation_in_scope", "topology_validation_in_scope", "source_promotion_authorized", "production_merge_authorized", "public_release_authorized", "historical_capability_reference_only", "active_policy_is_current_runtime_authority", "event182_authorized"} {
		if err := documentationLightweightV1Bool(v[k]); err != nil {
			return err
		}
	}
	if err := documentationLightweightV1Object(v["active_registry"], []string{"path", "sha256"}, nil); err != nil {
		return err
	}
	if err := documentationLightweightV1Object(v["unchanged_source_ledger"], []string{"path", "sha256", "pre_existing_mismatch_disclosed", "ledger_is_not_definitely_archival", "complete_dynamic_consumer_closure_claimed"}, map[string]bool{"pre_existing_mismatch_disclosed": true, "ledger_is_not_definitely_archival": true, "complete_dynamic_consumer_closure_claimed": true}); err != nil {
		return err
	}
	if err := documentationLightweightV1Object(v["byte_identical_archive"], []string{"archive_path", "predecessor_identity", "predecessor_sha256"}, nil); err != nil {
		return err
	}
	if err := documentationLightweightV1SafetyShape(v["runtime_safety_boundary"]); err != nil {
		return err
	}
	return documentationLightweightV1DocumentsAndMarkersShape(v["documents"], v["required_markers"])
}
func documentationLightweightV1Exact(v map[string]json.RawMessage, keys []string) error {
	if len(v) != len(keys) {
		return fmt.Errorf("%w: field count", errDocumentationLightweightV1Shape)
	}
	for _, k := range keys {
		if _, ok := v[k]; !ok {
			return fmt.Errorf("%w: missing %s", errDocumentationLightweightV1Shape, k)
		}
	}
	return nil
}
func documentationLightweightV1Object(raw json.RawMessage, keys []string, bools map[string]bool) error {
	var v map[string]json.RawMessage
	if jsonx.DecodeOneUnique(raw, &v, true, true) != nil {
		return errDocumentationLightweightV1Shape
	}
	if err := documentationLightweightV1Exact(v, keys); err != nil {
		return err
	}
	for _, k := range keys {
		if bools[k] {
			if err := documentationLightweightV1Bool(v[k]); err != nil {
				return err
			}
		} else if err := documentationLightweightV1String(v[k]); err != nil {
			return err
		}
	}
	return nil
}
func documentationLightweightV1SafetyShape(raw json.RawMessage) error {
	var v map[string]json.RawMessage
	if jsonx.DecodeOneUnique(raw, &v, true, true) != nil {
		return errDocumentationLightweightV1Shape
	}
	if err := documentationLightweightV1Exact(v, documentationLightweightV1SafetyKeys); err != nil {
		return err
	}
	for _, k := range documentationLightweightV1SafetyKeys {
		if err := documentationLightweightV1Bool(v[k]); err != nil {
			return err
		}
	}
	return nil
}
func documentationLightweightV1DocumentsAndMarkersShape(docs, markers json.RawMessage) error {
	var ds []json.RawMessage
	if jsonx.DecodeOneUnique(docs, &ds, true, true) != nil || len(ds) != len(documentationLightweightV1ExpectedDocuments) {
		return errDocumentationLightweightV1Shape
	}
	for _, d := range ds {
		var o map[string]json.RawMessage
		if jsonx.DecodeOneUnique(d, &o, true, true) != nil || documentationLightweightV1Exact(o, []string{"path", "sha256", "size"}) != nil || documentationLightweightV1String(o["path"]) != nil || documentationLightweightV1String(o["sha256"]) != nil || documentationLightweightV1PositiveNumber(o["size"]) != nil {
			return errDocumentationLightweightV1Shape
		}
	}
	var m map[string]json.RawMessage
	if jsonx.DecodeOneUnique(markers, &m, true, true) != nil || documentationLightweightV1Exact(m, mapKeys(documentationLightweightV1ExpectedDocuments)) != nil {
		return errDocumentationLightweightV1Shape
	}
	for _, raw := range m {
		var values []json.RawMessage
		if jsonx.DecodeOneUnique(raw, &values, true, true) != nil || len(values) == 0 {
			return errDocumentationLightweightV1Shape
		}
		for _, value := range values {
			if documentationLightweightV1String(value) != nil {
				return errDocumentationLightweightV1Shape
			}
		}
	}
	return nil
}
func documentationLightweightV1PositiveNumber(raw json.RawMessage) error {
	token := string(raw)
	if token == "" || strings.HasPrefix(token, "\"") || strings.ContainsAny(token, ".eE-") {
		return errDocumentationLightweightV1Shape
	}
	var n json.Number
	if jsonx.DecodeOneUnique(raw, &n, true, true) != nil {
		return errDocumentationLightweightV1Shape
	}
	value, err := n.Int64()
	if err != nil || value <= 0 {
		return errDocumentationLightweightV1Shape
	}
	return nil
}
func documentationLightweightV1String(raw json.RawMessage) error {
	var s string
	if jsonx.DecodeOneUnique(raw, &s, true, true) != nil || s == "" {
		return errDocumentationLightweightV1Shape
	}
	return nil
}
func documentationLightweightV1Bool(raw json.RawMessage) error {
	var b bool
	if (string(raw) != "true" && string(raw) != "false") || jsonx.DecodeOneUnique(raw, &b, true, true) != nil {
		return errDocumentationLightweightV1Shape
	}
	return nil
}
func documentationLightweightV1AllFalse(v map[string]bool) error {
	if len(v) != len(documentationLightweightV1SafetyKeys) {
		return errDocumentationLightweightV1Policy
	}
	for _, k := range documentationLightweightV1SafetyKeys {
		if value, ok := v[k]; !ok || value {
			return errDocumentationLightweightV1Policy
		}
	}
	return nil
}
func documentationLightweightV1RegistryBinding(root string) error {
	raw, err := jsonx.ReadFileBytes(filepath.Join(root, filepath.FromSlash(documentationLightweightV1RegistryPath)), documentationLightweightV1MaxBytes)
	if err != nil || documentationLightweightV1SHA256(raw) != documentationLightweightV1RegistrySHA256 {
		return errDocumentationLightweightV1Registry
	}
	var registry map[string]json.RawMessage
	if jsonx.DecodeOneUnique(raw, &registry, true, true) != nil {
		return errDocumentationLightweightV1Registry
	}
	safety, ok := registry["safety_boundary"]
	if !ok || documentationLightweightV1SafetyShape(safety) != nil {
		return errDocumentationLightweightV1Registry
	}
	var values map[string]bool
	if jsonx.DecodeOneUnique(safety, &values, true, true) != nil {
		return errDocumentationLightweightV1Registry
	}
	if err := documentationLightweightV1AllFalse(values); err != nil {
		return errDocumentationLightweightV1Registry
	}
	return nil
}
func documentationLightweightV1Fixture(t *testing.T, root string) string {
	t.Helper()
	fixture := t.TempDir()
	paths := append(mapKeys(documentationLightweightV1ExpectedDocuments), documentationLightweightV1ContractPath, documentationLightweightV1RegistryPath, "SOURCE-SHA256SUMS.txt")
	for _, path := range paths {
		writeDocumentationLightweightV1(t, filepath.Join(fixture, filepath.FromSlash(path)), readDocumentationLightweightV1(t, filepath.Join(root, filepath.FromSlash(path))))
	}
	return fixture
}
func replaceFixture(t *testing.T, path, old, new string) {
	t.Helper()
	before := readDocumentationLightweightV1(t, path)
	after := []byte(strings.Replace(string(before), old, new, 1))
	if string(before) == string(after) {
		t.Fatalf("mutation needle absent: %q", old)
	}
	writeDocumentationLightweightV1(t, path, after)
}
func readDocumentationLightweightV1(t *testing.T, path string) []byte {
	t.Helper()
	b, err := jsonx.ReadFileBytes(path, documentationLightweightV1MaxBytes)
	if err != nil {
		t.Fatal(err)
	}
	return b
}
func writeDocumentationLightweightV1(t *testing.T, path string, b []byte) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, b, 0600); err != nil {
		t.Fatal(err)
	}
}
func documentationLightweightV1SameMarkers(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}
func documentationLightweightV1SHA256(b []byte) string {
	sum := sha256.Sum256(b)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
func mapKeys[V any](m map[string]V) []string {
	keys := make([]string, 0, len(m))
	for k := range m {
		keys = append(keys, k)
	}
	return keys
}
