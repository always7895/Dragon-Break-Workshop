package projectgovernance

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestTakeoverPipelineV3StructureAndGuards(t *testing.T) {
	root := filepath.Join("..", "..")
	data, err := os.ReadFile(filepath.Join(root, "scripts", "development", "Run-TakeoverPipelineV3.ps1"))
	if err != nil {
		t.Fatalf("failed to read Run-TakeoverPipelineV3.ps1: %v", err)
	}
	content := string(data)

	for _, required := range []string{
		"$ReceiptPath",
		"$ImplementationPolicyPath",
		"$ReceiptPolicyPath",
		"$Repository",
		"REQUIRED_FOUR_LANES_MISSING",
		"EXACT_LANE_BINDING_FAILED",
		"Assert-SelectorEvidence",
		"Assert-RoutingDelta",
		"ROUTING_NOT_WORKFLOW_ONLY",
		"RECEIPT_HEAD_INDEPENDENT_REVALIDATION=PASS",
		"TAKEOVER_PIPELINE_V3=PASS",
		"Remove-Item -LiteralPath $temporary",
	} {
		if !strings.Contains(content, required) {
			t.Errorf("Run-TakeoverPipelineV3.ps1 missing required symbol or guard: %s", required)
		}
	}

	for _, prohibited := range []string{
		"run list",
		"hardwareprofile",
		"phase_g_dx11_argument_acceptance_probe_v1.ps1",
		"ModOpsSupervisor.exe",
		"taskkill",
	} {
		if strings.Contains(content, prohibited) {
			t.Errorf("Run-TakeoverPipelineV3.ps1 contains prohibited action or target: %s", prohibited)
		}
	}
}
