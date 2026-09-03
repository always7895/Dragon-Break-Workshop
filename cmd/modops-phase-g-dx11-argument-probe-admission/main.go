package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/phasegdx11argumentadmission"
)

func main() {
	data, err := io.ReadAll(io.LimitReader(os.Stdin, phasegdx11argumentadmission.MaxEvidenceBytes+1))
	if err != nil {
		fmt.Fprintln(os.Stderr, "read DX11 argument-probe evidence:", err)
		os.Exit(2)
	}

	decision, err := phasegdx11argumentadmission.AdmitBytes(data)
	if err != nil {
		invalid := map[string]any{
			"schema_version":                      phasegdx11argumentadmission.DecisionSchemaVersion,
			"status":                              "INVALID_OR_UNTRUSTED_EVIDENCE",
			"dx11_argument_accepted":              false,
			"d3d11_capability_qualified":          false,
			"ready_for_synthetic_trace_plan":      false,
			"ready_for_synthetic_trace_execution": false,
			"current_effective_runtime_authority": "ALL_FALSE",
			"runtime_action_authorized":           false,
			"action_performed":                    false,
			"findings":                            []string{err.Error()},
		}
		_ = json.NewEncoder(os.Stdout).Encode(invalid)
		os.Exit(3)
	}

	if err := json.NewEncoder(os.Stdout).Encode(decision); err != nil {
		fmt.Fprintln(os.Stderr, "encode DX11 argument-probe admission decision:", err)
		os.Exit(2)
	}
}
