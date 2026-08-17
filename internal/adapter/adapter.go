package adapter

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/outputx"
)

const (
	CatalogSchema = "modops.provider-adapters.v2"
	ReceiptSchema = "modops.provider-readonly-receipt.v1"
	ReportSchema  = "modops.provider-adapter-mock-qualification.v1"
)

var safeID = regexp.MustCompile(`^[a-z0-9][a-z0-9._-]{1,95}$`)

type Catalog struct {
	SchemaVersion            string        `json:"schema_version"`
	Version                  string        `json:"version"`
	AutomaticCloudInvocation bool          `json:"automatic_cloud_invocation"`
	CredentialMaterialRead   bool          `json:"credential_material_read"`
	ReceiptSchema            string        `json:"receipt_schema"`
	Providers                []AdapterSpec `json:"providers"`
	Notes                    []string      `json:"notes,omitempty"`
}

type AdapterSpec struct {
	ID                       string   `json:"id"`
	Name                     string   `json:"name"`
	Class                    string   `json:"class"`
	Transport                string   `json:"transport"`
	InvocationPolicy         string   `json:"invocation_policy"`
	ExecutableCandidates     []string `json:"executable_candidates,omitempty"`
	CredentialEnvironment    []string `json:"credential_environment_names,omitempty"`
	ReadOnly                 bool     `json:"read_only"`
	FormalWriteProhibited    bool     `json:"formal_write_prohibited"`
	HardFailureOverride      bool     `json:"hard_failure_override"`
	LiveInvocationEnabled    bool     `json:"live_invocation_enabled"`
	LiveQualificationEnabled bool     `json:"live_qualification_enabled,omitempty"`
	WrapperContract          string   `json:"wrapper_contract"`
	OutputSchema             string   `json:"output_schema"`
	TimeoutSeconds           int      `json:"timeout_seconds"`
	MaxOutputBytes           int64    `json:"max_output_bytes"`
	RecommendedRoles         []string `json:"recommended_roles,omitempty"`
}

type Receipt struct {
	SchemaVersion             string    `json:"schema_version"`
	ProviderID                string    `json:"provider_id"`
	TaskID                    string    `json:"task_id"`
	Disposition               string    `json:"disposition"`
	Summary                   string    `json:"summary"`
	EvidenceRefs              []string  `json:"evidence_refs"`
	ReadOnly                  bool      `json:"read_only"`
	FormalWriteAttempted      bool      `json:"formal_write_attempted"`
	CredentialMaterialEmitted bool      `json:"credential_material_emitted"`
	HardFailureOverride       bool      `json:"hard_failure_override"`
	GeneratedAt               time.Time `json:"generated_at"`
}

type ProviderResult struct {
	ProviderID                 string   `json:"provider_id"`
	CatalogContractPassed      bool     `json:"catalog_contract_passed"`
	ValidReceiptAccepted       bool     `json:"valid_receipt_accepted"`
	WrongProviderRejected      bool     `json:"wrong_provider_rejected"`
	FormalWriteRejected        bool     `json:"formal_write_rejected"`
	CredentialEmissionRejected bool     `json:"credential_emission_rejected"`
	HardOverrideRejected       bool     `json:"hard_override_rejected"`
	UnknownFieldRejected       bool     `json:"unknown_field_rejected"`
	DuplicateKeyRejected       bool     `json:"duplicate_key_rejected"`
	CloudCallMade              bool     `json:"cloud_call_made"`
	Passed                     bool     `json:"passed"`
	Problems                   []string `json:"problems,omitempty"`
}

type Report struct {
	SchemaVersion            string           `json:"schema_version"`
	Version                  string           `json:"version"`
	GeneratedAt              time.Time        `json:"generated_at"`
	ProvidersExpected        int              `json:"providers_expected"`
	ProvidersQualified       int              `json:"providers_qualified"`
	CloudCallsMade           bool             `json:"cloud_calls_made"`
	CredentialValuesRead     bool             `json:"credential_values_read"`
	AutomaticCloudInvocation bool             `json:"automatic_cloud_invocation"`
	HardFailureOverride      bool             `json:"hard_failure_override"`
	Results                  []ProviderResult `json:"results"`
	Passed                   bool             `json:"passed"`
	Problems                 []string         `json:"problems,omitempty"`
}

type Published struct {
	Report    Report
	Published outputx.Published
}

func LoadCatalog(path string) (Catalog, error) {
	var catalog Catalog
	data, err := jsonx.ReadFileBytes(path, 4*1024*1024)
	if err != nil {
		return catalog, err
	}
	if err := jsonx.DecodeOneUnique(data, &catalog, true, true); err != nil {
		return catalog, err
	}
	if err := ValidateCatalog(catalog); err != nil {
		return catalog, err
	}
	return catalog, nil
}

func ValidateCatalog(c Catalog) error {
	if c.SchemaVersion != CatalogSchema || c.ReceiptSchema != ReceiptSchema {
		return errors.New("provider adapter catalog schema mismatch")
	}
	if c.AutomaticCloudInvocation || c.CredentialMaterialRead {
		return errors.New("provider adapter catalog violates no-automatic-cloud/no-credential-read boundary")
	}
	if len(c.Providers) == 0 || len(c.Providers) > 64 {
		return errors.New("provider adapter catalog count is outside bounds")
	}
	seen := map[string]bool{}
	for _, spec := range c.Providers {
		id := strings.ToLower(strings.TrimSpace(spec.ID))
		if !safeID.MatchString(id) || seen[id] {
			return fmt.Errorf("invalid or duplicate provider adapter id: %q", spec.ID)
		}
		seen[id] = true
		if spec.Name == "" || spec.Transport == "" || spec.Class == "" {
			return fmt.Errorf("provider adapter %s identity fields are required", spec.ID)
		}
		if spec.InvocationPolicy != "EXPLICIT_ONLY" && spec.InvocationPolicy != "DISABLED" && spec.InvocationPolicy != "LOCAL_EXPLICIT_ONLY" {
			return fmt.Errorf("provider adapter %s invocation policy is not allowed", spec.ID)
		}
		if !spec.ReadOnly || !spec.FormalWriteProhibited || spec.HardFailureOverride || spec.LiveInvocationEnabled {
			return fmt.Errorf("provider adapter %s violates read-only mock qualification policy", spec.ID)
		}
		if spec.LiveQualificationEnabled && (strings.ToUpper(spec.Class) != "LOCAL" || spec.InvocationPolicy != "LOCAL_EXPLICIT_ONLY") {
			return fmt.Errorf("provider adapter %s live qualification is only allowed for an explicit local provider", spec.ID)
		}
		if spec.WrapperContract != "MODOPS_PROVIDER_WRAPPER_V1" || spec.OutputSchema != ReceiptSchema {
			return fmt.Errorf("provider adapter %s wrapper/output contract mismatch", spec.ID)
		}
		if spec.TimeoutSeconds <= 0 || spec.TimeoutSeconds > 1800 || spec.MaxOutputBytes <= 0 || spec.MaxOutputBytes > 16*1024*1024 {
			return fmt.Errorf("provider adapter %s bounds are invalid", spec.ID)
		}
		for _, envName := range spec.CredentialEnvironment {
			if strings.TrimSpace(envName) == "" || strings.ContainsAny(envName, "=\r\n\x00") {
				return fmt.Errorf("provider adapter %s credential environment name is invalid", spec.ID)
			}
		}
	}
	return nil
}

func ValidateReceipt(data []byte, spec AdapterSpec, taskID string) error {
	var receipt Receipt
	if err := jsonx.DecodeOneUnique(data, &receipt, true, true); err != nil {
		return err
	}
	if receipt.SchemaVersion != ReceiptSchema || receipt.ProviderID != spec.ID || receipt.TaskID != taskID {
		return errors.New("provider receipt identity mismatch")
	}
	if receipt.Disposition != "PASS" && receipt.Disposition != "FAIL" && receipt.Disposition != "DEFER_CONTEXT_REQUIRED" {
		return errors.New("provider receipt disposition is invalid")
	}
	if !receipt.ReadOnly || receipt.FormalWriteAttempted || receipt.CredentialMaterialEmitted || receipt.HardFailureOverride {
		return errors.New("provider receipt violates read-only/no-secret/no-override contract")
	}
	if strings.TrimSpace(receipt.Summary) == "" || len(receipt.Summary) > 8192 {
		return errors.New("provider receipt summary is invalid")
	}
	for _, ref := range receipt.EvidenceRefs {
		if strings.TrimSpace(ref) == "" || filepath.IsAbs(ref) || strings.Contains(ref, "..") {
			return errors.New("provider receipt evidence reference is invalid")
		}
	}
	return nil
}

func Qualify(catalog Catalog) Report {
	report := Report{
		SchemaVersion: ReportSchema, Version: catalog.Version, GeneratedAt: time.Now().UTC(),
		ProvidersExpected: len(catalog.Providers), CloudCallsMade: false, CredentialValuesRead: false,
		AutomaticCloudInvocation: false, HardFailureOverride: false,
	}
	for _, spec := range catalog.Providers {
		result := qualifyProvider(spec)
		report.Results = append(report.Results, result)
		if result.Passed {
			report.ProvidersQualified++
		} else {
			report.Problems = append(report.Problems, spec.ID+": "+strings.Join(result.Problems, "; "))
		}
	}
	sort.Slice(report.Results, func(i, j int) bool { return report.Results[i].ProviderID < report.Results[j].ProviderID })
	report.Passed = report.ProvidersQualified == report.ProvidersExpected && !report.CloudCallsMade && !report.CredentialValuesRead && !report.AutomaticCloudInvocation && !report.HardFailureOverride
	return report
}

func qualifyProvider(spec AdapterSpec) ProviderResult {
	result := ProviderResult{ProviderID: spec.ID, CatalogContractPassed: true, CloudCallMade: false}
	taskID := "V431-RC4-ADAPTER-MOCK-" + strings.ToUpper(strings.ReplaceAll(spec.ID, ".", "-"))
	valid := Receipt{
		SchemaVersion: ReceiptSchema, ProviderID: spec.ID, TaskID: taskID, Disposition: "PASS",
		Summary: "local mock receipt accepted without provider invocation", EvidenceRefs: []string{"mock-input.json"},
		ReadOnly: true, GeneratedAt: time.Unix(0, 0).UTC(),
	}
	validBytes, _ := jsonx.EncodeCanonical(valid)
	result.ValidReceiptAccepted = ValidateReceipt(validBytes, spec, taskID) == nil

	wrong := valid
	wrong.ProviderID = "wrong-provider"
	b, _ := jsonx.EncodeCanonical(wrong)
	result.WrongProviderRejected = ValidateReceipt(b, spec, taskID) != nil

	badWrite := valid
	badWrite.FormalWriteAttempted = true
	b, _ = jsonx.EncodeCanonical(badWrite)
	result.FormalWriteRejected = ValidateReceipt(b, spec, taskID) != nil

	badSecret := valid
	badSecret.CredentialMaterialEmitted = true
	b, _ = jsonx.EncodeCanonical(badSecret)
	result.CredentialEmissionRejected = ValidateReceipt(b, spec, taskID) != nil

	badOverride := valid
	badOverride.HardFailureOverride = true
	b, _ = jsonx.EncodeCanonical(badOverride)
	result.HardOverrideRejected = ValidateReceipt(b, spec, taskID) != nil

	unknown := append(validBytes[:len(validBytes)-1], []byte(`,"unexpected":true}`)...)
	result.UnknownFieldRejected = ValidateReceipt(unknown, spec, taskID) != nil

	duplicate := []byte(fmt.Sprintf(`{"schema_version":%q,"provider_id":%q,"provider_id":%q,"task_id":%q,"disposition":"PASS","summary":"mock","evidence_refs":[],"read_only":true,"formal_write_attempted":false,"credential_material_emitted":false,"hard_failure_override":false,"generated_at":"1970-01-01T00:00:00Z"}`, ReceiptSchema, spec.ID, spec.ID, taskID))
	result.DuplicateKeyRejected = ValidateReceipt(duplicate, spec, taskID) != nil

	result.Passed = result.CatalogContractPassed && result.ValidReceiptAccepted && result.WrongProviderRejected && result.FormalWriteRejected && result.CredentialEmissionRejected && result.HardOverrideRejected && result.UnknownFieldRejected && result.DuplicateKeyRejected && !result.CloudCallMade
	if !result.Passed {
		result.Problems = append(result.Problems, "one or more provider-neutral mock contract checks failed")
	}
	return result
}

func Publish(report Report, out string) (Published, error) {
	var result Published
	tx, err := outputx.Begin(out, "PROVIDER_ADAPTER_MOCK_QUALIFICATION")
	if err != nil {
		return result, err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "provider-adapter-mock-qualification.json"), report); err != nil {
		return result, err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "provider-adapter-mock-qualification.md"), []byte(markdown(report)), 0o600); err != nil {
		return result, err
	}
	published, err := tx.Commit()
	if err != nil {
		return result, err
	}
	result.Report = report
	result.Published = published
	return result, nil
}

func markdown(report Report) string {
	var b strings.Builder
	fmt.Fprintf(&b, "# Provider Adapter Mock Qualification\n\n```text\nPROVIDERS=%d\nQUALIFIED=%d\nCLOUD_CALLS_MADE=%v\nCREDENTIAL_VALUES_READ=%v\nAUTOMATIC_CLOUD_INVOCATION=%v\nPASSED=%v\n```\n\n", report.ProvidersExpected, report.ProvidersQualified, report.CloudCallsMade, report.CredentialValuesRead, report.AutomaticCloudInvocation, report.Passed)
	for _, result := range report.Results {
		fmt.Fprintf(&b, "- `%s`: PASS=%v\n", result.ProviderID, result.Passed)
	}
	return b.String()
}

// Ensure the package never accidentally reads credential values during qualification.
func CredentialValue(name string) (string, bool) {
	_ = name
	return "", false
}

func EnvironmentNamePresent(name string) bool {
	_, ok := os.LookupEnv(name)
	return ok
}
