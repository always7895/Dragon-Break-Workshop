package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/downloadplan"
)

func main() {
	manifestPath := flag.String("manifest", "", "path to Event101 acquisition manifest JSON")
	resolutionPath := flag.String("link-resolution", "", "path to Event102 non-sensitive link-resolution receipt JSON")
	flag.Parse()
	if *manifestPath == "" || *resolutionPath == "" {
		fmt.Fprintln(os.Stderr, "--manifest and --link-resolution are required")
		os.Exit(2)
	}
	manifestBytes, err := os.ReadFile(*manifestPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read acquisition manifest failed")
		os.Exit(1)
	}
	resolutionBytes, err := os.ReadFile(*resolutionPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read link-resolution receipt failed")
		os.Exit(1)
	}
	plan, err := downloadplan.Build(manifestBytes, resolutionBytes)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(plan); err != nil {
		fmt.Fprintln(os.Stderr, "encode download plan failed")
		os.Exit(1)
	}
}
