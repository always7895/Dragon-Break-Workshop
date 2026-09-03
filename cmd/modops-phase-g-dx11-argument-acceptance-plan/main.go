package main

import (
	"encoding/json"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/phasegdx11argumentplan"
)

func main() {
	plan := phasegdx11argumentplan.Build()
	if err := phasegdx11argumentplan.Validate(plan); err != nil {
		fmt.Fprintln(os.Stderr, "validate Phase G DX11 argument-acceptance plan:", err)
		os.Exit(2)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetEscapeHTML(false)
	if err := encoder.Encode(plan); err != nil {
		fmt.Fprintln(os.Stderr, "encode Phase G DX11 argument-acceptance plan:", err)
		os.Exit(2)
	}
}
