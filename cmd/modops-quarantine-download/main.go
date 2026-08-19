package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/quarantinedownload"
)

func main() {
	manifestPath := flag.String("manifest", "", "Event101 acquisition manifest JSON")
	planPath := flag.String("plan", "", "Event103 immutable quarantine download plan JSON")
	quarantineRoot := flag.String("quarantine-root", "", "empty local quarantine directory")
	maxArchiveBytes := flag.Int64("max-archive-bytes", 0, "maximum bytes allowed for any one archive")
	execute := flag.Bool("execute", false, "explicitly execute development-only quarantine downloads")
	flag.Parse()
	if !*execute || *manifestPath == "" || *planPath == "" || *quarantineRoot == "" || *maxArchiveBytes <= 0 {
		fmt.Fprintln(os.Stderr, "--execute, --manifest, --plan, --quarantine-root and positive --max-archive-bytes are required")
		os.Exit(2)
	}
	apiKey := os.Getenv("NEXUS_API_KEY")
	if apiKey == "" {
		fmt.Fprintln(os.Stderr, "NEXUS_API_KEY is required")
		os.Exit(2)
	}
	manifestBytes, err := os.ReadFile(*manifestPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read acquisition manifest")
		os.Exit(1)
	}
	planBytes, err := os.ReadFile(*planPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read immutable download plan")
		os.Exit(1)
	}
	executor := &quarantinedownload.Executor{}
	receipt, err := executor.Execute(context.Background(), manifestBytes, planBytes, apiKey, quarantinedownload.Options{
		QuarantineRoot:  *quarantineRoot,
		MaxArchiveBytes: *maxArchiveBytes,
	})
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(receipt); err != nil {
		fmt.Fprintln(os.Stderr, "encode quarantine download receipt")
		os.Exit(1)
	}
}
