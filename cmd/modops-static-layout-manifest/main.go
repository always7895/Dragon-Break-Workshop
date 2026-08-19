package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/staticlayout"
)

func main() {
	admissionPath := flag.String("payload-admission", "", "path to Event110 static payload admission JSON")
	reviewPath := flag.String("layout-review", "", "path to Event111 reviewed static layout decisions JSON")
	flag.Parse()

	if *admissionPath == "" || *reviewPath == "" {
		fmt.Fprintln(os.Stderr, "payload-admission and layout-review are required")
		os.Exit(2)
	}
	admissionBytes, err := os.ReadFile(*admissionPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event110 static payload admission")
		os.Exit(1)
	}
	reviewBytes, err := os.ReadFile(*reviewPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event111 static layout review")
		os.Exit(1)
	}
	manifest, err := staticlayout.Build(admissionBytes, reviewBytes)
	if err != nil {
		fmt.Fprintf(os.Stderr, "static layout manifest failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(manifest); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event111 reviewed static layout manifest")
		os.Exit(1)
	}
}
