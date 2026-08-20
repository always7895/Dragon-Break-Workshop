package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/executiontranscript"
)

func main() {
	planPath := flag.String("materialization-plan", "", "path to Event114 materialization plan JSON")
	preflightPath := flag.String("execution-preflight", "", "path to Event116 execution preflight JSON")
	maxOperationCount := flag.Int("max-operation-count", 0, "maximum file-intent count")
	maxDirectoryCount := flag.Int("max-directory-count", 0, "maximum directory-intent count")
	maxFileBytes := flag.Int64("max-file-bytes", 0, "maximum bytes for any planned file")
	maxTotalBytes := flag.Int64("max-total-bytes", 0, "maximum aggregate planned bytes")
	flag.Parse()

	if *planPath == "" || *preflightPath == "" || *maxOperationCount <= 0 || *maxDirectoryCount <= 0 || *maxFileBytes <= 0 || *maxTotalBytes <= 0 {
		fmt.Fprintln(os.Stderr, "materialization-plan, execution-preflight, and all transcript limits are required")
		os.Exit(2)
	}
	planBytes, err := os.ReadFile(*planPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event114 materialization plan")
		os.Exit(1)
	}
	preflightBytes, err := os.ReadFile(*preflightPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read Event116 execution preflight")
		os.Exit(1)
	}
	result, err := executiontranscript.Build(planBytes, preflightBytes, executiontranscript.Options{
		MaxOperationCount: *maxOperationCount,
		MaxDirectoryCount: *maxDirectoryCount,
		MaxFileBytes:      *maxFileBytes,
		MaxTotalBytes:     *maxTotalBytes,
	})
	if err != nil {
		fmt.Fprintf(os.Stderr, "execution transcript planning failed: %v\n", err)
		os.Exit(1)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(result); err != nil {
		fmt.Fprintln(os.Stderr, "encode Event117 execution transcript")
		os.Exit(1)
	}
}
