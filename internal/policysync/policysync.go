package policysync

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/supervisor"
)

const maxPolicyBytes = 1024 * 1024

var (
	policySchemaPattern  = regexp.MustCompile(`modops\.supervisor-policy\.v[0-9]+`)
	policyVersionPattern = regexp.MustCompile(`\$policy\.version\s*-ne\s*'([^']+)'`)
)

type policyIdentity struct {
	SchemaVersion string `json:"schema_version"`
	Version       string `json:"version"`
}

// Validate enforces parity between the authoritative Go build/policy identity,
// the packaged supervisor-policy.json, and the independent PowerShell 5.1 gate.
// This is intentionally stronger than schema-only validation: v4.5.0 RC1
// demonstrated that a stale PowerShell version literal can make every Windows
// installer fail even when the Go self-test otherwise passes.
func Validate(root string) error {
	policyPath := filepath.Join(root, "config", "supervisor-policy.json")
	policyBytes, err := os.ReadFile(policyPath)
	if err != nil {
		return fmt.Errorf("read supervisor policy: %w", err)
	}
	if len(policyBytes) == 0 || len(policyBytes) > maxPolicyBytes {
		return fmt.Errorf("supervisor policy size outside 1..%d bytes", maxPolicyBytes)
	}
	var identity policyIdentity
	if err := jsonx.DecodeOneUnique(policyBytes, &identity, false, true); err != nil {
		return fmt.Errorf("decode supervisor policy identity: %w", err)
	}
	if identity.SchemaVersion != supervisor.PolicySchema {
		return fmt.Errorf("Go/config policy schema mismatch: go=%s config=%s", supervisor.PolicySchema, identity.SchemaVersion)
	}
	if identity.Version != buildinfo.Version {
		return fmt.Errorf("Go/config policy version mismatch: go=%s config=%s", buildinfo.Version, identity.Version)
	}

	psPath := filepath.Join(root, "scripts", "Test-PowerShell-Compatibility-DEV4.ps1")
	psBytes, err := os.ReadFile(psPath)
	if err != nil {
		return fmt.Errorf("read PowerShell compatibility gate: %w", err)
	}
	psText := string(psBytes)
	expectedSchemaExpression := "$policy.schema_version -ne '" + supervisor.PolicySchema + "'"
	if !strings.Contains(psText, expectedSchemaExpression) {
		return fmt.Errorf("PowerShell policy schema expression mismatch; expected %q", expectedSchemaExpression)
	}

	matches := policySchemaPattern.FindAllString(psText, -1)
	unique := map[string]struct{}{}
	for _, match := range matches {
		unique[match] = struct{}{}
	}
	schemas := make([]string, 0, len(unique))
	for schema := range unique {
		schemas = append(schemas, schema)
	}
	sort.Strings(schemas)
	if len(schemas) != 1 || schemas[0] != supervisor.PolicySchema {
		return fmt.Errorf("PowerShell policy schema references are not singular/current: %v", schemas)
	}

	versionMatches := policyVersionPattern.FindAllStringSubmatch(psText, -1)
	if len(versionMatches) != 1 {
		return fmt.Errorf("PowerShell policy version expression count mismatch: %d", len(versionMatches))
	}
	if versionMatches[0][1] != buildinfo.Version {
		return fmt.Errorf("PowerShell policy version mismatch: go=%s powershell=%s", buildinfo.Version, versionMatches[0][1])
	}
	return nil
}
