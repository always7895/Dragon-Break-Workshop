package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"

	"skyrimmodops/supervisor/internal/phaseglocalcaptureplan"
)

func main() {
	data, err := io.ReadAll(io.LimitReader(os.Stdin, phaseglocalcaptureplan.MaxRequestBytes+1))
	if err != nil {
		emitInvalid(fmt.Errorf("read collection-plan request: %w", err))
		os.Exit(2)
	}
	request, err := phaseglocalcaptureplan.DecodeStrict(data)
	if err != nil {
		emitInvalid(err)
		os.Exit(2)
	}
	result, err := phaseglocalcaptureplan.Build(request)
	if encodeErr := json.NewEncoder(os.Stdout).Encode(result); encodeErr != nil {
		fmt.Fprintln(os.Stderr, "encode collection-plan result failed")
		os.Exit(2)
	}
	if err != nil {
		os.Exit(2)
	}
	if result.Status != phaseglocalcaptureplan.StatusReadyForSeparateAuthorization {
		os.Exit(3)
	}
}

func emitInvalid(err error) {
	result := phaseglocalcaptureplan.Result{
		SchemaVersion:                    phaseglocalcaptureplan.PlanResultSchemaVersion,
		Scope:                            phaseglocalcaptureplan.Scope,
		Status:                           phaseglocalcaptureplan.StatusInvalidRequest,
		ReadyForSeparateAuthorization:    false,
		DirectActionAuthorized:           false,
		ActionPerformed:                  false,
		CurrentEffectiveRuntimeAuthority: "ALL_FALSE",
		SceneIDs:                         []string{},
		Findings:                         []string{"INVALID_REQUEST: " + err.Error()},
	}
	_ = json.NewEncoder(os.Stdout).Encode(result)
}
