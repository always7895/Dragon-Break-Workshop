package adapter

import (
	"encoding/json"
	"testing"
)

func testCatalog() Catalog {
	return Catalog{
		SchemaVersion: CatalogSchema, Version: "test", ReceiptSchema: ReceiptSchema,
		Providers: []AdapterSpec{{
			ID: "anthropic-claude-code", Name: "Claude Code", Class: "CLOUD", Transport: "EXTERNAL_CLI_JSON",
			InvocationPolicy: "EXPLICIT_ONLY", ReadOnly: true, FormalWriteProhibited: true,
			WrapperContract: "MODOPS_PROVIDER_WRAPPER_V1", OutputSchema: ReceiptSchema,
			TimeoutSeconds: 60, MaxOutputBytes: 1024,
		}},
	}
}

func TestCatalogAndMockQualification(t *testing.T) {
	c := testCatalog()
	if err := ValidateCatalog(c); err != nil {
		t.Fatal(err)
	}
	report := Qualify(c)
	if !report.Passed || report.ProvidersQualified != 1 || report.CloudCallsMade || report.CredentialValuesRead {
		t.Fatalf("unexpected report: %+v", report)
	}
}

func TestDuplicateAndUnknownReceiptFieldsRejected(t *testing.T) {
	c := testCatalog()
	spec := c.Providers[0]
	dup := []byte(`{"schema_version":"modops.provider-readonly-receipt.v1","provider_id":"anthropic-claude-code","provider_id":"anthropic-claude-code","task_id":"T","disposition":"PASS","summary":"x","evidence_refs":[],"read_only":true,"formal_write_attempted":false,"credential_material_emitted":false,"hard_failure_override":false,"generated_at":"1970-01-01T00:00:00Z"}`)
	if ValidateReceipt(dup, spec, "T") == nil {
		t.Fatal("duplicate provider_id should be rejected")
	}
	var root map[string]any
	_ = json.Unmarshal(dup, &root) // ordinary json would silently collapse; production validator must not.
}

func TestCredentialValueNeverRead(t *testing.T) {
	if value, ok := CredentialValue("SECRET"); ok || value != "" {
		t.Fatal("credential value accessor must remain disabled")
	}
}

func TestLocalQualificationIsSeparateFromProductionInvocation(t *testing.T) {
	c := Catalog{
		SchemaVersion: CatalogSchema, Version: "test", ReceiptSchema: ReceiptSchema,
		Providers: []AdapterSpec{{
			ID: "local-llama-cpp", Name: "llama.cpp", Class: "LOCAL", Transport: "LOCAL_OPENAI_COMPAT",
			InvocationPolicy: "LOCAL_EXPLICIT_ONLY", ReadOnly: true, FormalWriteProhibited: true,
			LiveInvocationEnabled: false, LiveQualificationEnabled: true,
			WrapperContract: "MODOPS_PROVIDER_WRAPPER_V1", OutputSchema: ReceiptSchema,
			TimeoutSeconds: 60, MaxOutputBytes: 1024,
		}},
	}
	if err := ValidateCatalog(c); err != nil {
		t.Fatal(err)
	}
	c.Providers[0].LiveInvocationEnabled = true
	if ValidateCatalog(c) == nil {
		t.Fatal("production live invocation must remain disabled in the mock adapter catalog")
	}
}
