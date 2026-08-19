package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/layoutresolution"
)

func main() {
	manifestPath := flag.String("static-layout-manifest", "", "path to Event111 reviewed static layout manifest JSON")
	reviewPath := flag.String("resolution-review", "", "path to Event112 static layout resolution review JSON")
	flag.Parse()

	if *manifestPath == "" || *reviewPath == "" {
		fmt.Fprintln(os.Stderr, "static-layout-manifest and resolution-review are required")
		os.Exit(2)
	}
	manifestBytes, err := os.ReadFile(*manifestPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event111 reviewed static layout manifest")
		os.Exit(1)
	}
	reviewBytes, err := os.ReadFile(*reviewPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event112 static layout resolution review")
		os.Exit(1)
	}
	result, err := layoutresolution.Resolve(manifestBytes, reviewBytes)
	if err != nil {
		fmt.Fprintf(os.Stderr, "static layout resolution failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event112 static layout resolution")
		os.Exit(1)
	}
}
