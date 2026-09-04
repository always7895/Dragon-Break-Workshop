package main

import (
	"encoding/json"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/phasegsyntheticd3d11target"
)

func main() {
	plan := phasegsyntheticd3d11target.Build()
	if err := phasegsyntheticd3d11target.Validate(plan); err != nil {
		fmt.Fprintln(os.Stderr, "validate synthetic D3D11 target implementation and offline-qualification plan:", err)
		os.Exit(2)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetEscapeHTML(false)
	if err := encoder.Encode(plan); err != nil {
		fmt.Fprintln(os.Stderr, "encode synthetic D3D11 target implementation and offline-qualification plan:", err)
		os.Exit(2)
	}
}
