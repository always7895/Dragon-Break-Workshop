package coveragebaseline

import (
	"encoding/json"
	"strings"
	"testing"
)

const testPackages = `{"ImportPath":"skyrimmodops/supervisor/cmd/tool","Name":"main","GoFiles":["main.go"],"Imports":["skyrimmodops/supervisor/internal/core"]}
{"ImportPath":"skyrimmodops/supervisor/internal/core","Name":"core","GoFiles":["core.go"],"TestGoFiles":["core_test.go"]}
{"ImportPath":"skyrimmodops/supervisor/internal/empty","Name":"empty","GoFiles":["empty.go"]}
{"ImportPath":"skyrimmodops/supervisor/internal/testonly","Name":"testonly","TestGoFiles":["fixture_test.go"]}
`

const testCoverage = `mode: set
skyrimmodops/supervisor/cmd/tool/main.go:1.1,2.1 2 0
skyrimmodops/supervisor/internal/core/core.go:1.1,2.1 3 1
skyrimmodops/supervisor/internal/core/core.go:3.1,4.1 2 0
skyrimmodops/supervisor/internal/empty/empty.go:1.1,2.1 1 0
`

func TestGenerateClassifiesAndSummarizesDeterministically(t *testing.T) {
	packages, summary, err := Generate([]byte(testPackages), []byte(testCoverage))
	if err != nil {
		t.Fatal(err)
	}
	if len(packages) != 4 || packages[0].Classification != CommandDelegatesInternal ||
		packages[1].Classification != DirectTests || packages[2].Classification != NoDirectTests ||
		packages[3].Classification != TestOnly {
		t.Fatalf("classification drift: %#v", packages)
	}
	if summary.PackageCount != 4 || summary.CoveredStatements != 3 || summary.TotalStatements != 8 ||
		summary.DirectTestsCount != 1 || summary.CommandDelegatesInternalCount != 1 ||
		summary.NoDirectTestsCount != 1 || summary.TestOnlyCount != 1 {
		t.Fatalf("summary drift: %#v", summary)
	}
	if len(packages[0].InternalDependencies) != 1 || packages[0].InternalDependencies[0] != "skyrimmodops/supervisor/internal/core" {
		t.Fatal("internal dependency inventory drifted")
	}
}

func TestVerifyRejectsPackageAndCoverageRegression(t *testing.T) {
	c := validContract(t)
	if _, err := Verify(c, []byte(testPackages), []byte(testCoverage)); err != nil {
		t.Fatal(err)
	}
	regressed := strings.Replace(testCoverage, " 3 1", " 3 0", 1)
	if _, err := Verify(c, []byte(testPackages), []byte(regressed)); err == nil || !strings.Contains(err.Error(), "coverage regression") {
		t.Fatalf("coverage regression accepted: %v", err)
	}
	changed := strings.Replace(testPackages, `"TestGoFiles":["core_test.go"]`, `"TestGoFiles":[]`, 1)
	if _, err := Verify(c, []byte(changed), []byte(testCoverage)); err == nil || !strings.Contains(err.Error(), "inventory drift") {
		t.Fatalf("classification drift accepted: %v", err)
	}
	added := testPackages + `{"ImportPath":"skyrimmodops/supervisor/internal/new","Name":"new","GoFiles":["new.go"]}`
	if _, err := Verify(c, []byte(added), []byte(testCoverage)); err == nil || !strings.Contains(err.Error(), "cardinality") {
		t.Fatalf("new package accepted: %v", err)
	}
}

func TestDecodeContractRejectsDuplicateUnknownAndAuthority(t *testing.T) {
	c := validContract(t)
	raw, err := json.Marshal(c)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := DecodeContract(raw); err != nil {
		t.Fatal(err)
	}
	duplicate := strings.Replace(string(raw), `{"schema_version":`, `{"schema_version":"duplicate","Schema_Version":`, 1)
	if _, err := DecodeContract([]byte(duplicate)); err == nil || !strings.Contains(err.Error(), "case-fold-equivalent") {
		t.Fatalf("duplicate key accepted: %v", err)
	}
	unknown := strings.Replace(string(raw), `{"schema_version":`, `{"unknown":false,"schema_version":`, 1)
	if _, err := DecodeContract([]byte(unknown)); err == nil || !strings.Contains(err.Error(), "unknown field") {
		t.Fatalf("unknown field accepted: %v", err)
	}
	nestedUnknown := strings.Replace(string(raw), `"go_vet_required":true`, `"extra":false,"go_vet_required":true`, 1)
	if _, err := DecodeContract([]byte(nestedUnknown)); err == nil || !strings.Contains(err.Error(), "unknown field") {
		t.Fatalf("nested unknown field accepted: %v", err)
	}
	c.GameOrMO2AccessAuthorized = true
	raw, _ = json.Marshal(c)
	if _, err := DecodeContract(raw); err == nil || !strings.Contains(err.Error(), "widened authority") {
		t.Fatalf("authority widening accepted: %v", err)
	}
}

func TestParsersRejectMalformedInputs(t *testing.T) {
	if _, err := ParsePackages([]byte(`{"ImportPath":"x"}{"ImportPath":"x"}`)); err == nil {
		t.Fatal("duplicate package accepted")
	}
	for _, raw := range []string{"", "mode: count\n", "mode: set\nbad 1 0\n", "mode: set\nx/y.go:1 1 nope\n"} {
		if _, err := ParseCoverage([]byte(raw)); err == nil {
			t.Fatalf("malformed profile accepted: %q", raw)
		}
	}
}

func validContract(t *testing.T) Contract {
	t.Helper()
	packages, summary, err := Generate([]byte(testPackages), []byte(testCoverage))
	if err != nil {
		t.Fatal(err)
	}
	return Contract{
		SchemaVersion: SchemaVersion, Scope: Scope, DevelopmentOnly: true, PlanningOnly: true, ReadOnly: true,
		CanonicalGapRegisterIssue: 120, GapItem: "COVERAGE_AND_STATIC_ANALYSIS_BASELINE", Toolchain: "go1.26.5", CoverageMode: "set",
		CoverageFloorPolicy: "NONZERO_PACKAGE_FLOOR",
		StaticAnalysis:      StaticAnalysis{GoVetRequired: true, CodeQLAction: "github/codeql-action@sha256:test"}, Packages: packages, Summary: summary,
		DuplicateKeyRejectionRequired: true, StrictUnknownFieldRejectionRequired: true,
		ExactContractTopLevelFieldsRequired: true, ExactReceiptTopLevelFieldsRequired: true,
		ExactValidationLanesRequired: true, ExactSafetyBoundaryRequired: true,
		FullRepositoryRegressionRequired: true, GoModVerifyRequired: true, GoVetRequired: true,
		UTF8SecretScanRequired: true, UTF16SecretScanRequired: true,
		ReproducibleWindowsRuntimeIdentityRequired: true, ReadOnlyHardwareValidationRequired: true,
		SelfHostedCodeQLSARIFRequired: true, ReceiptOnlyChildRequired: true, ReceiptHeadRevalidationRequired: true,
	}
}
