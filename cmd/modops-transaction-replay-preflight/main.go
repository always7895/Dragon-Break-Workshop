package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/transactionpreflight"
)

func main() {
	transcriptPath := flag.String("transcript", "", "path to Event117 immutable exclusive creation transcript JSON")
	stagingRoot := flag.String("staging-root", "", "existing isolated staging root")
	destinationRoot := flag.String("destination-root", "", "proposed new destination root; must remain absent")
	destinationID := flag.String("destination-id", "", "opaque destination leaf identity")
	maxFileCount := flag.Int("max-file-count", 0, "maximum file intents allowed during replay preflight")
	maxDirectoryCount := flag.Int("max-directory-count", 0, "maximum directory intents allowed during replay preflight")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes allowed for any one source file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum aggregate bytes allowed during replay preflight")
	flag.Parse()

	if *transcriptPath == "" || *stagingRoot == "" || *destinationRoot == "" || *destinationID == "" || *maxFileCount <= 0 || *maxDirectoryCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "transcript, staging-root, destination-root, destination-id, and all verification limits are required")
		os.Exit(2)
	}
	transcriptBytes, err := os.ReadFile(*transcriptPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event117 transcript")
		os.Exit(1)
	}
	result, err := transactionpreflight.Inspect(transcriptBytes, transactionpreflight.Options{
		StagingRoot:       *stagingRoot,
		DestinationRoot:   *destinationRoot,
		DestinationID:     *destinationID,
		MaxFileCount:      *maxFileCount,
		MaxDirectoryCount: *maxDirectoryCount,
		MaxFileBytes:      *maxFileBytes,
		MaxTotalBytes:     *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "transaction replay preflight failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event118 transaction replay preflight")
		os.Exit(1)
	}
}
