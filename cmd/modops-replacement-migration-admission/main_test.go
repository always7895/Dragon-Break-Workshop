package main

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMigrationAdmissionCLIRejectsDuplicateKey(t *testing.T) {
	root := t.TempDir()
	ontology := filepath.Join(root, "ontology.json")
	if err := os.WriteFile(ontology, []byte(jsonFixture(`{'schema_version':'a','schema_version':'b'}`)), 0o600); err != nil {
		t.Fatalf("write ontology fixture: %v", err)
	}
	err := run([]string{
		"--feature-ontology", ontology,
		"--baseline", ontology,
		"--migration-bundle", ontology,
		"--invalidation-graph", ontology,
	}, &bytes.Buffer{})
	if err == nil || !strings.Contains(err.Error(), "duplicate JSON key") {
		t.Fatalf("expected duplicate-key rejection, got %v", err)
	}
}

func TestMigrationAdmissionCLIRejectsUnknownField(t *testing.T) {
	root := t.TempDir()
	ontology := filepath.Join(root, "ontology.json")
	baseline := filepath.Join(root, "baseline.json")
	if err := os.WriteFile(ontology, []byte(jsonFixture(`{'schema_version':'modops.event142-feature-ontology.v1','ontology_version':'foundation-v1','domain_keys':[],'features':[],'ontology_sha256':'','proposal_only':true,'filesystem_write_authorized':false,'network_calls_authorized':false,'formal_profile_write_authorized':false,'mod_activation_authorized':false,'loot_execution_authorized':false,'load_order_apply_authorized':false,'runtime_supervisor_integration_authorized':false}`)), 0o600); err != nil {
		t.Fatalf("write ontology fixture: %v", err)
	}
	if err := os.WriteFile(baseline, []byte(jsonFixture(`{'schema_version':'modops.event142-baseline-set-graph.v2','unknown':true}`)), 0o600); err != nil {
		t.Fatalf("write baseline fixture: %v", err)
	}
	err := run([]string{
		"--feature-ontology", ontology,
		"--baseline", baseline,
		"--migration-bundle", baseline,
		"--invalidation-graph", baseline,
	}, &bytes.Buffer{})
	if err == nil || !strings.Contains(err.Error(), "unknown field") {
		t.Fatalf("expected unknown-field rejection, got %v", err)
	}
}

func TestMigrationAdmissionCLIRejectsTrailingJSON(t *testing.T) {
	root := t.TempDir()
	ontology := filepath.Join(root, "ontology.json")
	if err := os.WriteFile(ontology, []byte(`{} {}`), 0o600); err != nil {
		t.Fatalf("write ontology fixture: %v", err)
	}
	err := run([]string{
		"--feature-ontology", ontology,
		"--baseline", ontology,
		"--migration-bundle", ontology,
		"--invalidation-graph", ontology,
	}, &bytes.Buffer{})
	if err == nil || !strings.Contains(err.Error(), "trailing JSON value") {
		t.Fatalf("expected trailing-JSON rejection, got %v", err)
	}
}

func jsonFixture(value string) string {
	return strings.ReplaceAll(value, "'", string(rune(34)))
}
