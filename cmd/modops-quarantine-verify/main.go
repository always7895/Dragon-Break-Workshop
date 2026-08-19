package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/quarantineverify"
)

func main() {
	planPath := flag.String("plan", "", "path to Event103 immutable quarantine download plan JSON")
	receiptPath := flag.String("download-receipt", "", "path to Event104 quarantine download receipt JSON")
	quarantineRoot := flag.String("quarantine-root", "", "quarantine transaction root")
	maxArchiveBytes := flag.Int64("max-archive-bytes", 0, "maximum bytes allowed for any one quarantine archive")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum total bytes allowed across the quarantine verification set")
	flag.Parse()

	if *planPath == "" || *receiptPath == "" || *quarantineRoot == "" || *maxArchiveBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "plan, download-receipt, quarantine-root, max-archive-bytes, and max-total-bytes are required")
		os.Exit(2)
	}
	planBytes, err := os.ReadFile(*planPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read immutable download plan")
		os.Exit(1)
	}
	receiptBytes, err := os.ReadFile(*receiptPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read quarantine download receipt")
		os.Exit(1)
	}
	seal, err := quarantineverify.Verify(planBytes, receiptBytes, quarantineverify.Options{
		QuarantineRoot:  *quarantineRoot,
		MaxArchiveBytes: *maxArchiveBytes,
		MaxTotalBytes:   *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "quarantine verification failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(seal); err != nil {
		fmt.Fprintln(os.Stderr, "encode quarantine archive seal")
		os.Exit(1)
	}
}
