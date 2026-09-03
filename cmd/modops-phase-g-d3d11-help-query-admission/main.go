package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/phasegd3d11helpadmission"
)

func main() {
	data, err := io.ReadAll(io.LimitReader(os.Stdin, phasegd3d11helpadmission.MaxProbeBytes+1))
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Phase G D3D11 help-query probe:", err)
		os.Exit(2)
	}

	decision, err := phasegd3d11helpadmission.AdmitBytes(data)
	if err != nil {
		invalid := map[string]any{
			"schema_version":                              phasegd3d11helpadmission.DecisionSchemaVersion,
			"status":                                      "INVALID_OR_UNTRUSTED_PROBE",
			"identity_continuity":                         false,
			"trace_help_query_completed":                  false,
			"d3d11_capability_status":                     "UNKNOWN_INVALID_EVIDENCE",
			"ready_for_exact_argument_acceptance_plan":    false,
			"ready_for_synthetic_trace":                   false,
			"ready_for_runtime_measurement_authorization": false,
			"current_effective_runtime_authority":         "ALL_FALSE",
			"runtime_action_authorized":                   false,
			"action_performed":                            false,
			"findings":                                    []string{err.Error()},
		}
		_ = json.NewEncoder(os.Stdout).Encode(invalid)
		os.Exit(3)
	}

	if err := json.NewEncoder(os.Stdout).Encode(decision); err != nil {
		fmt.Fprintln(os.Stderr, "encode Phase G D3D11 help-query decision:", err)
		os.Exit(2)
	}
}
