package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "ERROR:", err)
		os.Exit(1)
	}
}

func run() error {
	proposalPath := flag.String("proposal", "", "path to an Event100 proposal pipeline result JSON document")
	selectionPath := flag.String("file-selection", "", "path to an Event101 reviewed Nexus file selection JSON document")
	flag.Parse()
	if flag.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}
	if *proposalPath == "" || *selectionPath == "" {
		return errors.New("--proposal and --file-selection are required")
	}

	proposalBytes, err := os.ReadFile(*proposalPath)
	if err != nil {
		return fmt.Errorf("read proposal: %w", err)
	}
	selectionBytes, err := os.ReadFile(*selectionPath)
	if err != nil {
		return fmt.Errorf("read file selection: %w", err)
	}

	result, err := acquisitionmanifest.Build(proposalBytes, selectionBytes)
	if err != nil {
		return err
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetEscapeHTML(false)
	encoder.SetIndent("", "  ")
	return encoder.Encode(result)
}
