package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/phasegtoolidentity"
)

func main() {
	data, err := io.ReadAll(io.LimitReader(os.Stdin, phasegtoolidentity.MaxProbeBytes+1))
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Phase G tool identity probe:", err)
		os.Exit(2)
	}

	decision, err := phasegtoolidentity.AdmitBytes(data)
	if err != nil {
		invalid := map[string]any{
			"schema_version":                              "modops.phase-g-tool-identity-admission-decision.v1",
			"status":                                      "INVALID_OR_UNTRUSTED_PROBE",
			"identity_admitted":                           false,
			"exact_tool_qualified":                        false,
			"ready_for_synthetic_capability_proof":        false,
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
		fmt.Fprintln(os.Stderr, "encode Phase G tool identity decision:", err)
		os.Exit(2)
	}
}
