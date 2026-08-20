package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/materializeexec"
)

func main() {
	transcriptPath := flag.String("transcript", "", "path to Event117 immutable exclusive creation transcript JSON")
	preflightPath := flag.String("replay-preflight", "", "path to Event118 transaction replay preflight JSON")
	stagingRoot := flag.String("staging-root", "", "existing isolated staging root")
	destinationRoot := flag.String("destination-root", "", "new development materialization destination root")
	destinationID := flag.String("destination-id", "", "opaque destination leaf identity")
	developmentExecute := flag.Bool("development-execute", false, "explicitly authorize development-only exclusive materialization")
	maxFileCount := flag.Int("max-file-count", 0, "maximum file intents allowed")
	maxDirectoryCount := flag.Int("max-directory-count", 0, "maximum directory intents allowed")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes allowed for any one source file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum aggregate bytes allowed")
	flag.Parse()

	if !*developmentExecute {
		fmt.Fprintln(os.Stderr, "development-execute must be explicitly supplied; production invocation is not authorized")
		os.Exit(2)
	}
	if *transcriptPath == "" || *preflightPath == "" || *stagingRoot == "" || *destinationRoot == "" || *destinationID == "" || *maxFileCount <= 0 || *maxDirectoryCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "transcript, replay-preflight, staging-root, destination-root, destination-id, and all limits are required")
		os.Exit(2)
	}
	transcriptBytes, err := os.ReadFile(*transcriptPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event117 transcript")
		os.Exit(1)
	}
	preflightBytes, err := os.ReadFile(*preflightPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event118 replay preflight")
		os.Exit(1)
	}
	receipt, err := materializeexec.Execute(transcriptBytes, preflightBytes, materializeexec.Options{
		StagingRoot:       *stagingRoot,
		DestinationRoot:   *destinationRoot,
		DestinationID:     *destinationID,
		MaxFileCount:      *maxFileCount,
		MaxDirectoryCount: *maxDirectoryCount,
		MaxFileBytes:      *maxFileBytes,
		MaxTotalBytes:     *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "exclusive materialization failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(receipt); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event119 materialization receipt")
		os.Exit(1)
	}
}
