package coveragebaseline

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"sort"
	"strconv"
	"strings"
)

const (
	SchemaVersion = "modops.post-event181-coverage-static-analysis-baseline-contract.v1"
	Scope         = "DEVELOPMENT_ONLY_POST_EVENT181_COVERAGE_STATIC_ANALYSIS_BASELINE_V1"
	ModulePath    = "skyrimmodops/supervisor"
	MaxRawBytes   = 16 << 20
)

const (
	DirectTests              = "DIRECT_TESTS"
	CommandDelegatesInternal = "COMMAND_DELEGATES_TO_INTERNAL"
	NoDirectTests            = "NO_DIRECT_TESTS"
	TestOnly                 = "TEST_ONLY"
)

type StaticAnalysis struct {
	GoVetRequired bool   `json:"go_vet_required"`
	CodeQLAction  string `json:"codeql_action"`
}

type Summary struct {
	PackageCount                  int `json:"package_count"`
	DirectTestsCount              int `json:"direct_tests_count"`
	CommandDelegatesInternalCount int `json:"command_delegates_to_internal_count"`
	NoDirectTestsCount            int `json:"no_direct_tests_count"`
	TestOnlyCount                 int `json:"test_only_count"`
	CoveredStatements             int `json:"covered_statements"`
	TotalStatements               int `json:"total_statements"`
}

type PackageBaseline struct {
	ImportPath           string   `json:"import_path"`
	Classification       string   `json:"classification"`
	CoveredStatements    int      `json:"covered_statements"`
	TotalStatements      int      `json:"total_statements"`
	DirectTestFiles      int      `json:"direct_test_files"`
	InternalDependencies []string `json:"internal_dependencies"`
}

type SafetyBoundary struct {
	AutomaticModDeletionAuthorized        bool `json:"automatic_mod_deletion_authorized"`
	CloudAutomaticInvocationAuthorized    bool `json:"cloud_automatic_invocation_authorized"`
	FilesystemMutationAuthorized          bool `json:"filesystem_mutation_authorized"`
	FormalProfileWriteAuthorized          bool `json:"formal_profile_write_authorized"`
	GameOrMO2ExecutionAuthorized          bool `json:"game_or_mo2_execution_authorized"`
	InstallationAuthorized                bool `json:"installation_authorized"`
	LootOrLoadOrderApplyAuthorized        bool `json:"loot_or_load_order_apply_authorized"`
	ModActivationAuthorized               bool `json:"mod_activation_authorized"`
	ProductionMergeAuthorized             bool `json:"production_merge_authorized"`
	PublicReleaseAuthorized               bool `json:"public_release_authorized"`
	RuntimeActionAuthorized               bool `json:"runtime_action_authorized"`
	RuntimeOperationalExecutionAuthorized bool `json:"runtime_operational_execution_authorized"`
	SourcePromotionAuthorized             bool `json:"source_promotion_authorized"`
}

type PublicReleaseBoundary struct {
	ProductionMergeAuthorized bool `json:"production_merge_authorized"`
	PublicReleaseAuthorized   bool `json:"public_release_authorized"`
	SourcePromotionAuthorized bool `json:"source_promotion_authorized"`
}

type Contract struct {
	SchemaVersion                              string                `json:"schema_version"`
	Scope                                      string                `json:"scope"`
	DevelopmentOnly                            bool                  `json:"development_only"`
	PlanningOnly                               bool                  `json:"planning_only"`
	ReadOnly                                   bool                  `json:"read_only"`
	ConsumesEventIdentity                      bool                  `json:"consumes_event_identity"`
	CanonicalGapRegisterIssue                  int                   `json:"canonical_gap_register_issue"`
	GapItem                                    string                `json:"gap_item"`
	Toolchain                                  string                `json:"toolchain"`
	CoverageMode                               string                `json:"coverage_mode"`
	CoverageFloorPolicy                        string                `json:"coverage_floor_policy"`
	StaticAnalysis                             StaticAnalysis        `json:"static_analysis"`
	Packages                                   []PackageBaseline     `json:"packages"`
	Summary                                    Summary               `json:"summary"`
	DuplicateKeyRejectionRequired              bool                  `json:"duplicate_key_rejection_required"`
	StrictUnknownFieldRejectionRequired        bool                  `json:"strict_unknown_field_rejection_required"`
	ExactContractTopLevelFieldsRequired        bool                  `json:"exact_contract_top_level_fields_required"`
	ExactReceiptTopLevelFieldsRequired         bool                  `json:"exact_receipt_top_level_fields_required"`
	ExactValidationLanesRequired               bool                  `json:"exact_validation_lanes_required"`
	ExactSafetyBoundaryRequired                bool                  `json:"exact_safety_boundary_required"`
	FullRepositoryRegressionRequired           bool                  `json:"full_repository_regression_required"`
	GoModVerifyRequired                        bool                  `json:"go_mod_verify_required"`
	GoVetRequired                              bool                  `json:"go_vet_required"`
	UTF8SecretScanRequired                     bool                  `json:"utf8_secret_scan_required"`
	UTF16SecretScanRequired                    bool                  `json:"utf16_secret_scan_required"`
	ReproducibleWindowsRuntimeIdentityRequired bool                  `json:"reproducible_windows_runtime_identity_required"`
	ReadOnlyHardwareValidationRequired         bool                  `json:"read_only_hardware_validation_required"`
	SelfHostedCodeQLSARIFRequired              bool                  `json:"self_hosted_codeql_sarif_required"`
	ReceiptOnlyChildRequired                   bool                  `json:"receipt_only_child_required"`
	ReceiptHeadRevalidationRequired            bool                  `json:"receipt_head_revalidation_required"`
	OperationalCapacityConsumptionAuthorized   bool                  `json:"operational_capacity_consumption_authorized"`
	GameOrMO2AccessAuthorized                  bool                  `json:"game_or_mo2_access_authorized"`
	ExecutionAuthorityGranted                  bool                  `json:"execution_authority_granted"`
	CaptureAuthorityGranted                    bool                  `json:"capture_authority_granted"`
	MutationAuthorityGranted                   bool                  `json:"mutation_authority_granted"`
	Event182Authorized                         bool                  `json:"event182_authorized"`
	ProductionMergeAuthorized                  bool                  `json:"production_merge_authorized"`
	PublicReleaseAuthorized                    bool                  `json:"public_release_authorized"`
	SourcePromotionAuthorized                  bool                  `json:"source_promotion_authorized"`
	PredecessorReceiptPath                     string                `json:"predecessor_receipt_path"`
	PredecessorReceiptSHA256                   string                `json:"predecessor_receipt_sha256"`
	WorkflowPath                               string                `json:"workflow_path"`
	CommandPath                                string                `json:"command_path"`
	SourcePath                                 string                `json:"source_path"`
	UnitTestPath                               string                `json:"unit_test_path"`
	GovernanceTestPath                         string                `json:"governance_test_path"`
	BoundFileSHA256                            map[string]string     `json:"bound_file_sha256"`
	SafetyBoundary                             SafetyBoundary        `json:"safety_boundary"`
	PublicReleaseBoundary                      PublicReleaseBoundary `json:"public_release_boundary"`
}

type goListPackage struct {
	ImportPath   string   `json:"ImportPath"`
	Name         string   `json:"Name"`
	GoFiles      []string `json:"GoFiles"`
	CgoFiles     []string `json:"CgoFiles"`
	TestGoFiles  []string `json:"TestGoFiles"`
	XTestGoFiles []string `json:"XTestGoFiles"`
	Imports      []string `json:"Imports"`
}

type coverageCounts struct{ covered, total int }

func DecodeContract(raw []byte) (Contract, error) {
	if len(raw) == 0 || len(raw) > MaxRawBytes {
		return Contract{}, fmt.Errorf("contract size %d is outside 1..%d", len(raw), MaxRawBytes)
	}
	if err := rejectDuplicateOrFoldedKeys(raw); err != nil {
		return Contract{}, err
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	var c Contract
	if err := dec.Decode(&c); err != nil {
		return Contract{}, err
	}
	if err := requireEOF(dec); err != nil {
		return Contract{}, err
	}
	if err := ValidateContract(c); err != nil {
		return Contract{}, err
	}
	return c, nil
}

func ParsePackages(raw []byte) ([]goListPackage, error) {
	dec := json.NewDecoder(bytes.NewReader(raw))
	var out []goListPackage
	seen := map[string]bool{}
	for {
		var p goListPackage
		err := dec.Decode(&p)
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return nil, fmt.Errorf("decode go list package: %w", err)
		}
		if p.ImportPath == "" || seen[p.ImportPath] {
			return nil, fmt.Errorf("missing or duplicate package %q", p.ImportPath)
		}
		seen[p.ImportPath] = true
		out = append(out, p)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ImportPath < out[j].ImportPath })
	return out, nil
}

func ParseCoverage(raw []byte) (map[string]coverageCounts, error) {
	s := bufio.NewScanner(bytes.NewReader(raw))
	s.Buffer(make([]byte, 64*1024), MaxRawBytes)
	if !s.Scan() || strings.TrimSpace(s.Text()) != "mode: set" {
		return nil, errors.New("coverage profile mode must be set")
	}
	out := map[string]coverageCounts{}
	for s.Scan() {
		line := strings.TrimSpace(s.Text())
		if line == "" {
			continue
		}
		fields := strings.Fields(line)
		if len(fields) != 3 {
			return nil, fmt.Errorf("malformed coverage line %q", line)
		}
		colon := strings.IndexByte(fields[0], ':')
		if colon <= 0 {
			return nil, fmt.Errorf("malformed coverage position %q", fields[0])
		}
		slash := strings.LastIndex(fields[0][:colon], "/")
		if slash <= 0 {
			return nil, fmt.Errorf("malformed coverage position %q", fields[0])
		}
		pkg := fields[0][:slash]
		statements, err := strconv.Atoi(fields[1])
		if err != nil || statements < 0 {
			return nil, fmt.Errorf("invalid statement count %q", fields[1])
		}
		count, err := strconv.Atoi(fields[2])
		if err != nil || count < 0 {
			return nil, fmt.Errorf("invalid execution count %q", fields[2])
		}
		v := out[pkg]
		v.total += statements
		if count > 0 {
			v.covered += statements
		}
		out[pkg] = v
	}
	if err := s.Err(); err != nil {
		return nil, err
	}
	return out, nil
}

func Generate(packagesRaw, coverageRaw []byte) ([]PackageBaseline, Summary, error) {
	packages, err := ParsePackages(packagesRaw)
	if err != nil {
		return nil, Summary{}, err
	}
	coverage, err := ParseCoverage(coverageRaw)
	if err != nil {
		return nil, Summary{}, err
	}
	result := make([]PackageBaseline, 0, len(packages))
	for _, p := range packages {
		if !strings.HasPrefix(p.ImportPath, ModulePath) {
			return nil, Summary{}, fmt.Errorf("package %q is outside module", p.ImportPath)
		}
		deps := internalDependencies(p.Imports)
		b := PackageBaseline{
			ImportPath: p.ImportPath, Classification: classify(p, deps),
			DirectTestFiles:      len(p.TestGoFiles) + len(p.XTestGoFiles),
			InternalDependencies: deps,
		}
		if v, ok := coverage[p.ImportPath]; ok {
			b.CoveredStatements, b.TotalStatements = v.covered, v.total
		}
		result = append(result, b)
	}
	summary := summarize(result)
	return result, summary, nil
}

func Verify(c Contract, packagesRaw, coverageRaw []byte) (Summary, error) {
	current, summary, err := Generate(packagesRaw, coverageRaw)
	if err != nil {
		return Summary{}, err
	}
	if len(current) != len(c.Packages) {
		return Summary{}, fmt.Errorf("package set cardinality changed: current=%d baseline=%d", len(current), len(c.Packages))
	}
	for i := range current {
		got, want := current[i], c.Packages[i]
		if got.ImportPath != want.ImportPath || got.Classification != want.Classification ||
			got.TotalStatements != want.TotalStatements || got.DirectTestFiles != want.DirectTestFiles ||
			!equalStrings(got.InternalDependencies, want.InternalDependencies) {
			return Summary{}, fmt.Errorf("package inventory drift at %q", want.ImportPath)
		}
		if want.CoveredStatements > 0 && got.CoveredStatements == 0 {
			return Summary{}, fmt.Errorf("coverage regression for %q: package coverage collapsed from nonzero to zero", want.ImportPath)
		}
	}
	return summary, nil
}

func ValidateContract(c Contract) error {
	if c.SchemaVersion != SchemaVersion || c.Scope != Scope || !c.DevelopmentOnly || !c.PlanningOnly || !c.ReadOnly || c.ConsumesEventIdentity {
		return errors.New("contract identity or development-only boundary drifted")
	}
	if c.CanonicalGapRegisterIssue != 120 || c.GapItem != "COVERAGE_AND_STATIC_ANALYSIS_BASELINE" || c.Toolchain != "go1.26.5" || c.CoverageMode != "set" || c.CoverageFloorPolicy != "NONZERO_PACKAGE_FLOOR" {
		return errors.New("baseline identity drifted")
	}
	if !c.StaticAnalysis.GoVetRequired || c.StaticAnalysis.CodeQLAction == "" {
		return errors.New("static analysis baseline is incomplete")
	}
	if !(c.DuplicateKeyRejectionRequired && c.StrictUnknownFieldRejectionRequired && c.ExactContractTopLevelFieldsRequired && c.ExactReceiptTopLevelFieldsRequired && c.ExactValidationLanesRequired && c.ExactSafetyBoundaryRequired && c.FullRepositoryRegressionRequired && c.GoModVerifyRequired && c.GoVetRequired && c.UTF8SecretScanRequired && c.UTF16SecretScanRequired && c.ReproducibleWindowsRuntimeIdentityRequired && c.ReadOnlyHardwareValidationRequired && c.SelfHostedCodeQLSARIFRequired && c.ReceiptOnlyChildRequired && c.ReceiptHeadRevalidationRequired) {
		return errors.New("required validation invariant disabled")
	}
	if c.OperationalCapacityConsumptionAuthorized || c.GameOrMO2AccessAuthorized || c.ExecutionAuthorityGranted || c.CaptureAuthorityGranted || c.MutationAuthorityGranted || c.Event182Authorized || c.ProductionMergeAuthorized || c.PublicReleaseAuthorized || c.SourcePromotionAuthorized {
		return errors.New("contract widened authority")
	}
	if c.SafetyBoundary != (SafetyBoundary{}) || c.PublicReleaseBoundary != (PublicReleaseBoundary{}) {
		return errors.New("nested authority boundary widened")
	}
	if len(c.Packages) == 0 || summarize(c.Packages) != c.Summary {
		return errors.New("package summary does not bind baseline")
	}
	previous := ""
	for _, p := range c.Packages {
		if p.ImportPath <= previous || p.ImportPath == "" || p.CoveredStatements < 0 || p.CoveredStatements > p.TotalStatements || p.DirectTestFiles < 0 {
			return fmt.Errorf("invalid or non-canonical package baseline %q", p.ImportPath)
		}
		if p.Classification != DirectTests && p.Classification != CommandDelegatesInternal && p.Classification != NoDirectTests && p.Classification != TestOnly {
			return fmt.Errorf("unknown classification %q", p.Classification)
		}
		if !strictStrings(p.InternalDependencies) {
			return fmt.Errorf("dependencies are not canonical for %q", p.ImportPath)
		}
		previous = p.ImportPath
	}
	return nil
}

func classify(p goListPackage, deps []string) string {
	source := len(p.GoFiles)+len(p.CgoFiles) > 0
	tests := len(p.TestGoFiles)+len(p.XTestGoFiles) > 0
	if !source && tests {
		return TestOnly
	}
	if tests {
		return DirectTests
	}
	if p.Name == "main" && len(deps) > 0 {
		return CommandDelegatesInternal
	}
	return NoDirectTests
}

func internalDependencies(imports []string) []string {
	seen := map[string]bool{}
	for _, v := range imports {
		if strings.HasPrefix(v, ModulePath+"/internal/") {
			seen[v] = true
		}
	}
	out := make([]string, 0, len(seen))
	for v := range seen {
		out = append(out, v)
	}
	sort.Strings(out)
	return out
}

func summarize(packages []PackageBaseline) Summary {
	s := Summary{PackageCount: len(packages)}
	for _, p := range packages {
		s.CoveredStatements += p.CoveredStatements
		s.TotalStatements += p.TotalStatements
		switch p.Classification {
		case DirectTests:
			s.DirectTestsCount++
		case CommandDelegatesInternal:
			s.CommandDelegatesInternalCount++
		case NoDirectTests:
			s.NoDirectTestsCount++
		case TestOnly:
			s.TestOnlyCount++
		}
	}
	return s
}

func strictStrings(v []string) bool {
	for i := 1; i < len(v); i++ {
		if v[i-1] >= v[i] {
			return false
		}
	}
	return true
}

func equalStrings(a, b []string) bool {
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

func requireEOF(dec *json.Decoder) error {
	var extra any
	if err := dec.Decode(&extra); !errors.Is(err, io.EOF) {
		return errors.New("trailing JSON value")
	}
	return nil
}

func rejectDuplicateOrFoldedKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	var walk func() error
	walk = func() error {
		tok, err := dec.Token()
		if err != nil {
			return err
		}
		d, ok := tok.(json.Delim)
		if !ok {
			return nil
		}
		switch d {
		case '{':
			seen := map[string]string{}
			for dec.More() {
				kt, err := dec.Token()
				if err != nil {
					return err
				}
				key, ok := kt.(string)
				if !ok {
					return errors.New("object key is not a string")
				}
				folded := strings.ToLower(key)
				if prior, ok := seen[folded]; ok {
					return fmt.Errorf("duplicate or case-fold-equivalent JSON key %q conflicts with %q", key, prior)
				}
				seen[folded] = key
				if err := walk(); err != nil {
					return err
				}
			}
			_, err = dec.Token()
			return err
		case '[':
			for dec.More() {
				if err := walk(); err != nil {
					return err
				}
			}
			_, err = dec.Token()
			return err
		default:
			return fmt.Errorf("unexpected delimiter %q", d)
		}
	}
	if err := walk(); err != nil {
		return err
	}
	var extra any
	if err := dec.Decode(&extra); !errors.Is(err, io.EOF) {
		return errors.New("trailing JSON value")
	}
	return nil
}
