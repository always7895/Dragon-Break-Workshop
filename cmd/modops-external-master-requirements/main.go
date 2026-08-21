package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/externalmasterrequirements"
)

func main() {
	dispositionPath := flag.String("disposition", "", "path to Event123 external master disposition JSON")
	maxDistinct := flag.Int("max-distinct-external-masters", 0, "maximum distinct external masters allowed")
	maxReferences := flag.Int("max-master-references", 0, "maximum external master references allowed")
	flag.Parse()

	if *dispositionPath == "" || *maxDistinct <= 0 || *maxReferences <= 0 {
		fmt.Fprintln(os.Stderr, "disposition and all verification limits are required")
		os.Exit(2)
	}

	dispositionBytes, err := os.ReadFile(*dispositionPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event123 external master disposition")
		os.Exit(1)
	}
	document, err := externalmasterrequirements.Build(dispositionBytes, externalmasterrequirements.Options{
		MaxDistinctExternalMasters: *maxDistinct,
		MaxMasterReferences:        *maxReferences,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "external master requirements failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(document); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event124 external master requirements")
		os.Exit(1)
	}
}
