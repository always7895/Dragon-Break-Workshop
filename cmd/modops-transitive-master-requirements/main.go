package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/transitivemasterrequirements"
)

func main() {
	dispositionPath := flag.String("disposition", "", "path to Event128 transitive master disposition JSON")
	maxMasters := flag.Int("max-transitive-masters", 0, "maximum distinct transitive masters allowed")
	maxReferences := flag.Int("max-master-references", 0, "maximum transitive master references allowed")
	flag.Parse()

	if *dispositionPath == "" || *maxMasters <= 0 || *maxReferences <= 0 {
		fmt.Fprintln(os.Stderr, "disposition and all verification limits are required")
		os.Exit(2)
	}

	dispositionBytes, err := os.ReadFile(*dispositionPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event128 transitive master disposition")
		os.Exit(1)
	}
	document, err := transitivemasterrequirements.Build(dispositionBytes, transitivemasterrequirements.Options{
		MaxTransitiveMasters: *maxMasters,
		MaxMasterReferences:  *maxReferences,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "transitive master requirements failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(document); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event129 transitive master requirements")
		os.Exit(1)
	}
}
