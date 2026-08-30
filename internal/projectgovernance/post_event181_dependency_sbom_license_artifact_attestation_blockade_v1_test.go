package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/releaseattestation"
)

const (
	releaseBlockadeV1Contract  = "config/post-event181-dependency-sbom-license-artifact-attestation-blockade-v1-contract.json"
	releaseBlockadeV1Inventory = "config/post-event181-dependency-sbom-license-artifact-attestation-blockade-v1-inventory.json"
	releaseBlockadeV1SBOM      = "config/post-event181-dependency-sbom-license-artifact-attestation-blockade-v1-sbom.spdx.json"
	releaseBlockadeV1Receipt   = "config/post-event181-dependency-sbom-license-artifact-attestation-blockade-v1-validation-receipt.json"
	releaseBlockadeV1Workflow  = ".github/workflows/pr-post-event181-dependency-sbom-license-artifact-attestation-blockade-v1-self-hosted-validation.yml"
)

func TestPostEvent181DependencySBOMLicenseArtifactAttestationBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	contract := decodeReleaseBlockadeContract(t, root)
	inventoryRaw := readReleaseBlockadeFile(t, root, releaseBlockadeV1Inventory)
	inventory, err := releaseattestation.DecodeInventory(inventoryRaw)
	if err != nil {
		t.Fatal(err)
	}
	sbomRaw := readReleaseBlockadeFile(t, root, releaseBlockadeV1SBOM)
	sbom, err := releaseattestation.DecodeSPDX(sbomRaw)
	if err != nil {
		t.Fatal(err)
	}
	if len(inventory.GoModules) != 1 || len(inventory.Actions) != 3 || len(inventory.Archives) != 35 || len(sbom.Packages) != 4 || len(sbom.Files) != 35 {
		t.Fatal("release-blockade dependency or SPDX inventory cardinality drifted")
	}
	wantActions := map[string]string{
		"actions/checkout":     "3d3c42e5aac5ba805825da76410c181273ba90b1",
		"actions/setup-go":     "b7ad1dad31e06c5925ef5d2fc7ad053ef454303e",
		"github/codeql-action": "ff2f1c621b7f889edc0d3c761ac2e6a3f8cdb0dd",
	}
	for _, action := range inventory.Actions {
		if wantActions[action.Repository] != action.Ref || action.LicenseSPDX != "MIT" {
			t.Fatalf("Action pin or license proof drifted: %+v", action)
		}
	}
	if inventory.GoModules[0].LicenseStatus != "UNKNOWN_NO_ROOT_LICENSE" || !contract.ReleaseQualificationBlocked || contract.Status != releaseattestation.ReleaseBlocked || inventory.ReleaseEligible {
		t.Fatal("unknown project license no longer fails closed")
	}

	boundPaths := []string{
		releaseBlockadeV1Workflow,
		releaseBlockadeV1Inventory,
		releaseBlockadeV1SBOM,
		"cmd/modops-release-attestation-blockade/main.go",
		"internal/releaseattestation/model.go",
		"internal/releaseattestation/model_test.go",
		"internal/projectgovernance/post_event181_dependency_sbom_license_artifact_attestation_blockade_v1_test.go",
	}
	if len(contract.BoundFileSHA256) != len(boundPaths) {
		t.Fatal("contract bound-file cardinality drifted")
	}
	for _, path := range boundPaths {
		if got := releaseBlockadeSHA256(readReleaseBlockadeFile(t, root, path)); got != contract.BoundFileSHA256[path] {
			t.Fatalf("contract bound-file identity drifted: %s", path)
		}
	}
	if got := releaseBlockadeSHA256(readReleaseBlockadeFile(t, root, contract.PredecessorReceiptPath)); got != contract.PredecessorReceiptSHA256 {
		t.Fatal("predecessor receipt byte identity drifted")
	}
	for _, legacy := range contract.LegacyEvidence {
		if got := releaseBlockadeSHA256(readReleaseBlockadeFile(t, root, legacy.Path)); got != legacy.SHA256 {
			t.Fatalf("legacy evidence changed without review: %s", legacy.Path)
		}
	}

	receiptPath := filepath.Join(root, filepath.FromSlash(releaseBlockadeV1Receipt))
	receiptRaw, err := os.ReadFile(receiptPath)
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	receipt, err := releaseattestation.DecodeReceipt(receiptRaw)
	if err != nil {
		t.Fatal(err)
	}
	implementationPaths := append([]string{releaseBlockadeV1Contract}, boundPaths[1:]...)
	if len(receipt.ImplementationFileSHA256) != len(implementationPaths) {
		t.Fatal("receipt implementation-file cardinality drifted")
	}
	for _, path := range implementationPaths {
		if got := releaseBlockadeSHA256(readReleaseBlockadeFile(t, root, path)); got != receipt.ImplementationFileSHA256[path] {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
}

func TestPostEvent181DependencySBOMLicenseArtifactAttestationBlockadeV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	contractRaw := readReleaseBlockadeFile(t, root, releaseBlockadeV1Contract)
	duplicate := strings.Replace(string(contractRaw), `{`, `{"Schema_Version":"duplicate",`, 1)
	if _, err := releaseattestation.DecodeContract([]byte(duplicate)); err == nil {
		t.Fatal("duplicate or case-fold-equivalent contract key accepted")
	}
	inventoryRaw := readReleaseBlockadeFile(t, root, releaseBlockadeV1Inventory)
	unknown := strings.Replace(string(inventoryRaw), `{`, `{"unknown":false,`, 1)
	if _, err := releaseattestation.DecodeInventory([]byte(unknown)); err == nil {
		t.Fatal("unknown inventory field accepted")
	}
	sbomRaw := readReleaseBlockadeFile(t, root, releaseBlockadeV1SBOM)
	missing := strings.Replace(string(sbomRaw), `  "dataLicense": "CC0-1.0",`+"\n", "", 1)
	if _, err := releaseattestation.DecodeSPDX([]byte(missing)); err == nil {
		t.Fatal("SPDX document with a missing exact key accepted")
	}
}

func decodeReleaseBlockadeContract(t *testing.T, root string) releaseattestation.Contract {
	t.Helper()
	raw := readReleaseBlockadeFile(t, root, releaseBlockadeV1Contract)
	contract, err := releaseattestation.DecodeContract(raw)
	if err != nil {
		t.Fatal(err)
	}
	if contract.WorkflowPath != releaseBlockadeV1Workflow || contract.InventoryPath != releaseBlockadeV1Inventory || contract.SBOMPath != releaseBlockadeV1SBOM {
		t.Fatal("release-blockade control paths drifted")
	}
	return contract
}

func readReleaseBlockadeFile(t *testing.T, root, path string) []byte {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func releaseBlockadeSHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func TestPostEvent181DependencySBOMLicenseArtifactAttestationBlockadeV1ExactStructKeys(t *testing.T) {
	for _, typ := range []reflect.Type{
		reflect.TypeOf(releaseattestation.Contract{}), reflect.TypeOf(releaseattestation.Inventory{}),
		reflect.TypeOf(releaseattestation.SPDXDocument{}), reflect.TypeOf(releaseattestation.Receipt{}),
		reflect.TypeOf(releaseattestation.ValidationLanes{}), reflect.TypeOf(releaseattestation.SafetyBoundary{}),
	} {
		seen := map[string]bool{}
		for i := 0; i < typ.NumField(); i++ {
			name := strings.Split(typ.Field(i).Tag.Get("json"), ",")[0]
			if name == "" || seen[name] {
				t.Fatalf("missing or duplicate JSON field tag in %s", typ.Name())
			}
			seen[name] = true
		}
	}
}
